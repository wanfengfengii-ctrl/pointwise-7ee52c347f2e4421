# 河畔朗读直播服务

河畔社区朗读社团的音控把伴读录音和两支话筒按节目时基切成同步帧。值班员点收帧、试播公开声并为两位朗读员登记耳机。朗读员换耳机后可以继续领指定帧的返听。班后可凭原交付号复听。

## 运行

在仓库根目录使用 Python 3.11，仅需标准库。

```sh
python3 -B -m delivery.http --db live.sqlite3 --port 8000
python3 -B check_project.py
python3 -B incident.py
```

第一条命令在 `127.0.0.1` 运行服务，按 Ctrl+C 结束。后二条可独立运行。`check_project.py` 由项目控制台提供并运行 `tests` 下的完整回归。也可用 `python3 -B -m unittest discover` 直接发现测试。演示读取 `samples/shift.json`，使用独立临时数据库、真实本机 HTTP 和随机可用端口。测试夹具在同一班次中通过运行装配关闭制播会话，HTTP 服务继续提供点收后的取流和复听。该动作没有单独的 HTTP 接口。

## 一个班次

1. 音控发布节目号、两位朗读员及其话筒、每秒采样数和每帧样本数。节目配置在班次中固定。
2. 音控提交对齐的背景、甲话筒和乙话筒样本，由服务冻结指定节目帧和出处。
3. 值班员把冻结件原样送交点收。成功得到节目、原帧号及该节目内的点收次序。
4. 听众按节目和帧号领取公开声。服务提交本次声音和实际帧出处，返回交付号。
5. 制播停机后，值班员给耳机 H 绑定甲。甲从指定的实收帧领取其个人返听。
6. 值班员把 H 换给乙。乙以同一副耳机领取同一帧，得到属于乙的新交付。
7. 班后按甲的原交付号复听，仍听到当时交给甲的声音。

## 音频与身份

`sample_rate` 以正整数 Hz 表示，`frame_samples` 为每路正整数样本数。PCM 使用 −128 至 127 的整数，零表示静音。三路必须同时提交，每路须准确达到帧长。空轨、短轨、多尾、布尔值、小数、空值及越界 PCM 都会使本次封存失败。公开声在每个位置先求三路整数和再限幅。返听在每个位置排除本人话筒，对剩余两路求和再限幅。帧 `(80,70,30)` 的公开声、甲、乙依次为 `127、110、127`。帧 `(70,70,30)` 的公开声也为 `127`，甲的返听为 `100`。背景原始轨保存在制播会话内。

帧号为非负整数，与实收次序分别保留。节目、朗读员、话筒和耳机标识为非空白 Unicode 字符串且不含 NUL。朗读员及话筒分别在一个节目内唯一，显示名可以相同。同字节的两支话筒仍有独立身份，同值的两个帧仍各有原出处。换绑只影响之后读取绑定的请求。

## HTTP JSON

六个接口均接收 `POST` 和 `Content-Type: application/json`。成功时返回 HTTP 200 和一个 JSON 对象。字段名称区分大小写。以下示例的参数可从 `samples/shift.json` 取值。

| 路径 | 请求对象 | 成功内容 |
| --- | --- | --- |
| `/program` | `program_id`、`sample_rate`、`frame_samples`、`readers`。`readers` 按甲、乙顺序列出两个对象，每个含 `reader_id`、`microphone_id`、`display_name`。 | 固定节目配置。同号同定义重提返回原配置。 |
| `/seal` | `program_id`、`frame_no`、`tracks`。`tracks` 包含 `background`、`a`、`b` 三个 PCM 数组。 | `program_id`、`frame_no`、`packet`。`packet` 是原样转交点收的字符串。会话内同帧同轨可重提。 |
| `/accept` | 原样提交 `/seal` 返回的三个字段。 | `program_id`、`frame_no`、`receipt_order`。完全相同的材料重投返回原实收位置。 |
| `/bind` | `program_id`、`headset_id`、`reader_id`。 | `program_id`、`headset_id`、`reader_id`、`microphone_id`。 |
| `/audio` | `program_id`、`frame_no`，公开领取时省略 `headset_id`，个人返听时提供 `headset_id`。 | 交付对象。 |
| `/replay` | `delivery_id`，为正整数。 | 原交付对象，含原交付号。 |

例如，发布样例节目后，封存样例第一帧使用以下请求体。

```json
{"program_id":"river","frame_no":1,"tracks":{"background":[80],"a":[70],"b":[30]}}
```

交付对象含 `delivery_id`、`samples`、`receipt_order`、`provenance` 和 `channel`。`provenance` 含 `program_id`、`frame_no`、`sample_rate`、`frame_samples` 以及按节目顺序排列的两组 `reader_id` 和 `microphone_id`。公开声道为 `{"kind":"public"}`。返听声道的 `kind` 为 `monitor`，另含实际 `reader_id`、`microphone_id` 和 `headset_id`。成功取流每次产生新交付号，复听始终使用原号。

错误对象含 `error` 和 `message`。无效参数使用 `400 INVALID_REQUEST`。坏封存件使用 `400 INVALID_PACKET`。点收会检查内外键、固定节目出处及时基，以及 PCM 和交接数据的形状及范围。同号节目冲突、同会话封存冲突、同键异件分别返回 `409 PROGRAM_CONFLICT`、`409 SOURCE_CONFLICT`、`409 RECEIPT_CONFLICT`。未知节目返回 `404 PROGRAM_NOT_FOUND`，绑定目标不属于节目时返回 `400 INVALID_BINDING`。缺实收、耳机未绑定和未知交付号分别返回 `404 FRAME_NOT_RECEIVED`、`404 HEADSET_UNBOUND` 和 `404 DELIVERY_NOT_FOUND`。制播会话关闭后，封存返回 `503 SOURCE_OFFLINE`。

## 保存与回归

首次点收与点收次序一起提交。拒收保留原实收和次序。取流在同一个短读取快照中确定实收与本次绑定，成功交付提交后才回包。缺实收或缺绑定时不会写交付记录。用原数据库文件重复启动会保留节目、实收、绑定和交付记录。重启建立新的制播会话。

`tests/test_production_flow.py` 覆盖发布、声轨验收、冻结、点收重投及重开。`tests/test_audience_flow.py` 覆盖错件、冲突、同值异帧、公开声饱和与抵消、精确取帧及缺帧。`tests/test_monitor_flow.py` 覆盖停源、同公开声对照、负端限幅、换绑、同字节身份、跨节目隔离及原号复听。演示经同一 HTTP 链输出 `POINTWISE_SCENARIO`，其中包含实际 PCM、独立手算预期及换绑后的原号复听结果。
