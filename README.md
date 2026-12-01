# 河畔朗读直播服务

河畔社区朗读社团的音控把伴读录音和两支话筒按节目时基切成同步帧。值班员点收帧、试播公开声并为两位朗读员登记耳机。朗读员换耳机后可以继续领指定帧的返听。班后可凭原交付号复听。

## 运行

在仓库根目录使用 Python 3.11，仅需标准库。

```sh
python3 -B -m delivery.http --db live.sqlite3 --port 8000
python3 -B -m field.http --db field.sqlite3 --port 8001
python3 -B check_project.py
python3 -B incident.py
python3 -B loop_check_demo.py
```

第一条命令在 `127.0.0.1` 运行点收服务，按 Ctrl+C 结束。第二条在另一个回环端口上运行独立的现场服务，使用各自的 SQLite 文件，两端只通过签名 JSON 交接。后三条可独立运行。`check_project.py` 由项目控制台提供并运行 `tests` 下的完整回归。也可用 `python3 -B -m unittest discover` 直接发现测试。演示读取 `samples/shift.json`，使用独立临时数据库、真实本机 HTTP 和随机可用端口。测试夹具在同一班次中通过运行装配关闭制播会话，HTTP 服务继续提供点收后的取流和复听。该动作没有单独的 HTTP 接口。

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

## 回灌校听

回灌校听从目标话筒的录轨中逐点扣除现场扬声器的实际出声，恢复未削波的干声后再按原规则混音。业务规则以 `LOOP_CHECK.md` 为准，每个节目至多一轮。点收端（`delivery.http`）与现场端（`field.http`）各自在回环地址上提供 HTTP，使用独立持久库，装件和实播原执均带 HMAC-SHA256 签名。点收端新增三个入口，现场端新增两个入口。

点收端：

| 路径 | 请求 | 说明 |
| --- | --- | --- |
| `/loop-check/open` | `loop_id`、`program_id`、`headset_id`、`frame_no`、`microphone_id`、含两项的 `delivery_ids`；开轮指定另给 `selected_delivery_id` | 返回 `loop_id`、`policy`（`preselected` 或 `site_first`）和签过名的 `installation`。 |
| `/loop-check/capture` | `loop_id`、`tracks`（轨名同 `/seal`） | 缺已核实原执时返回 `202`，齐件后正式实收。 |
| `/loop-check/confirm` | `loop_id`、`receipt`（现场实播原执） | 缺录轨时返回 `202`，齐件后正式实收。 |

现场端：

| 路径 | 请求 | 说明 |
| --- | --- | --- |
| `/loop-check/install` | 原样提交点收端签出的 `installation` | 返回 `loop_id`。签名不符返回 `409 UNTRUSTED_ARTIFACT`。 |
| `/loop-check/play` | `loop_id`、`delivery_id` | 经扬声器模拟提交一次实际出声，返回签名原执（含 `playback_id`）。同参重发返回同一实响号；换选或违反开轮指定返回 `409 LOOP_CONFLICT`。 |

`capture` 与 `confirm` 可乱序递交。只有一份材料时返回 HTTP 202，正文含 `loop_id` 和 `missing`（缺项为 `capture` 或 `receipt`）。待核目标走普通 `/audio` 同样返回 202 且无交付号，走普通 `/accept` 返回 `409 LOOP_PENDING`。两份材料核齐后返回 200，含 `program_id`、`frame_no`、`receipt_order` 和 `loop_check`（含 `loop_id` 与实际实播的 `delivery_id`）；该帧之后的 `/audio` 与 `/replay` 交付对象都带相同的 `loop_check`，且这一帧只占一次实收次序。扣除回灌后干声越界返回 `409 DRY_VOICE_OUT_OF_RANGE`，已存待核材料保留且不新增实收。串轮、异件、换选等返回 `409 LOOP_CONFLICT`，未知引用返回 `404 LOOP_NOT_FOUND`，非法请求返回 `400 INVALID_REQUEST`。

## 保存与回归

首次点收与点收次序一起提交。拒收保留原实收和次序。取流在同一个短读取快照中确定实收与本次绑定，成功交付提交后才回包。缺实收或缺绑定时不会写交付记录。用原数据库文件重复启动会保留节目、实收、绑定和交付记录。重启建立新的制播会话。

`tests/test_production_flow.py` 覆盖发布、声轨验收、冻结、点收重投及重开。`tests/test_audience_flow.py` 覆盖错件、冲突、同值异帧、公开声饱和与抵消、精确取帧及缺帧。`tests/test_monitor_flow.py` 覆盖停源、同公开声对照、负端限幅、换绑、同字节身份、跨节目隔离及原号复听。`tests/test_loop_check.py` 覆盖回灌校听的两种放音口径、乱序递交、待核 202、停机重开、失答重领、串轮与伪造原执、干声越界及每节目一轮。演示经同一 HTTP 链输出 `POINTWISE_SCENARIO`，其中包含实际 PCM、独立手算预期及换绑后的原号复听结果；`loop_check_demo.py` 经点收与现场两条独立 HTTP 链输出 `LOOP_CHECK_SCENARIO`。
