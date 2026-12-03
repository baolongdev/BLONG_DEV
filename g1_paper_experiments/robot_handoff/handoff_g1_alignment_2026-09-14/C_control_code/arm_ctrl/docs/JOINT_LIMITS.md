# Joint serial number & limits (Unitree G1)

Nguồn: Unitree _Joint Serial Number and Limits_ + URDF `g1_body29`.  
Code: `arm_ctrl/constants.py` → `G1_JOINT_LIMITS_RAD` / `G1_JOINT_SERIAL_NAMES` (**copy 1:1**).

Realtime arm CLI chỉ điều khiển **15–28**; **12–14** (waist) bị **hold** không cho user set.

## Full body (rad)

|  Index | Joint Name           | limit(rad)                    |
| -----: | -------------------- | ----------------------------- |
|      0 | L_LEG_HIP_PITCH      | -2.5307~2.8798                |
|      1 | L_LEG_HIP_ROLL       | -0.5236~2.9671                |
|      2 | L_LEG_HIP_YAW        | -2.7576~2.7576                |
|      3 | L_LEG_KNEE           | -0.087267~2.8798              |
|      4 | L_LEG_ANKLE_PITCH    | -0.87267~0.5236               |
|      5 | L_LEG_ANKLE_ROLL     | -0.2618~0.2618                |
|      6 | R_LEG_HIP_PITCH      | -2.5307~2.8798                |
|      7 | R_LEG_HIP_ROLL       | -2.9671~0.5236                |
|      8 | R_LEG_HIP_YAW        | -2.7576~2.7576                |
|      9 | R_LEG_KNEE           | -0.087267~2.8798              |
|     10 | R_LEG_ANKLE_PITCH    | -0.87267~0.5236               |
|     11 | R_LEG_ANKLE_ROLL     | -0.2618~0.2618                |
|     12 | WAIST_YAW            | -2.618~2.618                  |
|     13 | WAIST_ROLL           | -0.52~0.52                    |
|     14 | WAIST_PITCH          | -0.52~0.52                    |
| **15** | **L_SHOULDER_PITCH** | **-3.0892~2.6704**            |
| **16** | **L_SHOULDER_ROLL**  | **-1.5882~2.2515**            |
| **17** | **L_SHOULDER_YAW**   | **-2.618~2.618**              |
| **18** | **L_ELBOW**          | **-1.0472~2.0944**            |
| **19** | **L_WRIST_ROLL**     | **-1.972222054~1.972222054**  |
| **20** | **L_WRIST_PITCH**    | **-1.614429558~1.614429558**  |
| **21** | **L_WRIST_YAW**      | **-1.614429558~1.614429558**  |
| **22** | **R_SHOULDER_PITCH** | **-3.0892~2.6704**            |
| **23** | **R_SHOULDER_ROLL**  | **-2.2515~1.5882** (mirror L) |
| **24** | **R_SHOULDER_YAW**   | **-2.618~2.618**              |
| **25** | **R_ELBOW**          | **-1.0472~2.0944**            |
| **26** | **R_WRIST_ROLL**     | **-1.972222054~1.972222054**  |
| **27** | **R_WRIST_PITCH**    | **-1.614429558~1.614429558**  |
| **28** | **R_WRIST_YAW**      | **-1.614429558~1.614429558**  |

## Alias CLI (arm)

| Alias               | id      | Tên         |
| ------------------- | ------- | ----------- |
| L0..L6              | 15–21   | Left arm    |
| R0..R6              | 22–28   | Right arm   |
| `le` / `re`         | 18 / 25 | Elbow       |
| `lsp` `lsr` `lsy` … |         | short names |

Vượt limit → clamp + `WARN limit: ...`.

```bash
python3 scripts/control.py list   # in bảng arm + full body
```

`LIMIT_MARGIN_RAD` trong `constants.py` (mặc định `0`) = đúng biên hãng; tăng nhẹ nếu muốn buffer phần mềm.
