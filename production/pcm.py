PCM_MIN = -128
PCM_MAX = 127


def validate_sample(value: object) -> int:
    if type(value) is not int or not PCM_MIN <= value <= PCM_MAX:
        raise ValueError('PCM sample must be an integer between -128 and 127')
    return value


def clip_sample(value: int) -> int:
    return max(PCM_MIN, min(PCM_MAX, value))
