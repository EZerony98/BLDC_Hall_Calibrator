# BLDC 霍尔磁钢实测采集

使用 LabJack T7/T7-Pro 读取反电势 U/V/W 和霍尔 A/B/C。上位机支持手动反拖实测，也可通过欧姆龙 FINS/UDP 执行自动标定。

## 开始测量

1. 接入 LabJack T7。手输电机 SN 或用扫码枪扫入，按回车或点击「确认 SN」。按条码前缀自动带入机型，也可手动选择配方。已存在合格实测记录的 SN 会提示是否复测。
2. 点击「开始采集」。T7 连接后连续读取数据，两个图共用毫秒时间轴。接线检查时可直接查看波形。
3. 在工装侧手动反拖。波形满足解算条件后，界面显示实测转速、Clarke-Park 同步相量角及距目标电角。测角不可用的原因显示在「测角状态」中。
4. 点击「停止采集」后保留最后一帧。「记录本次测量」将已确认 SN 对应的实测判定写入生产记录，NG 同时留存原始波形。「保存当前帧」可导出带 SN 的 NPZ，也可在采集中使用。

实时页和研发页保存的六路波形文件名包含机型、该帧绑定的电机 SN 和时间。无 SN 时用 `NOSN` 标记，文件内保存完整的 SN 信息。

程序以 T7 实际返回的扫描率绘图。LJM 报告的丢扫在波形中以断点显示，该帧角度留空。[LabJack 流采集说明](https://support.labjack.com/docs/estreamstart-ljm-user-s-guide)

## 通道与设置

在 config/devices.json 的 labjack 节修改连接方式、IP、目标扫描率、单帧时长及调理参数。重启软件后加载修改。以太网连接失败时可按 fallback_usb 设置回退到 USB。

| 信号 | 默认 FIO 模式 | AIN 模式 |
| --- | --- | --- |
| U/V/W 调理后电压 | AIN0、AIN1、AIN2 | AIN0、AIN1、AIN2 |
| 霍尔 A/B/C | FIO0、FIO1、FIO2，显示数字电平 | AIN3、AIN4、AIN5，显示输入电压并按 hall_threshold_v 判定电平 |

可用 hall_input_mode 选择 FIO 或 AIN。反电势曲线显示采集卡端电压，分压还原和相移补偿用于测角。导出的 NPZ 包含每路数据、实际扫描率、设备标识、采集时间和丢扫数。AIN 模式同时保存霍尔端电压及转换后的逻辑电平。

`16MP2-24V` 和 `10MP2-24VHA` 配方以 AIN0、AIN1、AIN2 的 U、V、W 相电压为基准，正向扣除 −150°，反向扣除 +30°。两款配方使用 ±10 V 量程，`16MP2-24V` 的正向目标角为 +1.22°。配方可通过 `bemf_angle_reference` 指定这一基准。其他配方沿用设备或波形记录的基准，`ni_line_voltage` 按旧 NI 的 `W−U、U−V、V−W` 计算。NPZ 保存原始波形及采集时使用的基准。

测角以正向反拖的反电势极性为基准。反向反拖时统一反电势相位后再计算霍尔相量角，残余偏差按实际转向对应的配方目标计算。

## 标定与研发

「标定与记录」显示测角雷达盘、反电势及霍尔诊断、PASS/NG、当班统计、SQLite 历史记录和 CSV 导出。旧记录在来源列显示为「历史」。本次实测记录用于复测检查、当班统计、后道电流关联和 SPC。

反电势指示灯显示三相幅值不平衡度，超过配方上限时给出黄色提示。研发诊断页可查看 U/V/W 峰值，配方编辑页可设置拓扑基准角、占空比范围、120° 相间角容差和不平衡提示上限。

首次进入「研发分析」时验证工程师密码，解锁有效至程序退出。Windows 双击 `配置研发密码.bat`，在记事本的 `BLDC_ENGINEER_PASSWORD=` 后填写密码并以 UTF-8 保存，然后点击「研发分析」。密码配置保存在当前 Windows 用户的 `%LOCALAPPDATA%\BLDC_Hall_Calibrator\.env`。macOS 使用 `~/Library/Application Support/BLDC_Hall_Calibrator/.env`。程序优先使用项目外 `.env` 中配置的密码，其次读取环境变量和项目目录的 `.env`。

五个视图包含双游标同步波形、Clarke / Park 轨迹、占空比和逐极诊断、FFT 及回弹样本、Excel/CSV 电流回归、配方保存和 SPC/CPK。工具栏支持读取既有 NPZ/CSV 波形。当前双向测量由操作员按提示手动反拖，两次采集分别核对 CW 和 CCW。

研发页的「加载 CW+CCW 双波形算磁滞」依次读取正转和反转 NPZ，用当前机型配方计算两向角度、几何中心角和磁滞半角，并同时显示两向的占空比与反电势不平衡度。

## PLC 闭环

在现场上电后长按设备复位键 2 秒。上位机点击「连接 PLC」，确认 SN，待 PLC 显示自动和启动就绪后，点击「开始自动测试」。PLC 用 D3511 确认 D3510 的启动序号，负责装夹、稳速和调角。上位机在步序 30 且收到新测角序号 D3514 时采集一帧 T7，先写机械补偿角及判定 D3517–D3519，最后写 D3515。PLC 用 D3520 确认接收。判定为调角时等待下一轮测角请求，判定为 PASS 或 NG 时等 PLC 回到待机后存档。

「停止自动测试」置位 D3512，PLC 反馈轴零速且退出自动循环后解除。PLC 实际模式由 D3521 读取，现场反馈值为 0 禁止、1 手动、2 自动。在手动模式可以继续使用 T7 实时采集。上位机通过 D3530 请求切换模式，通过 D3531–D3533 下发反拖和夹具动作，最后写 D3529 请求序号并等待 D3528 确认。当前点表的执行状态和故障码地址待填，系统日志会显示 PLC 确认收到请求。

PLC 操作按钮可点击。自动测试按 SN、点位和 PLC 状态检查启动条件。手动模式下，上位机发送反拖和夹具动作请求，由 PLC 根据工装状态判断是否执行。工具栏的「系统日志」可查看当前会话的 FINS 收发、DM 数据、PLC 状态和确认序号。勾选「显示轮询和心跳」可查看这两类报文。

FINS/UDP 默认使用 `192.168.250.1:9600`，节点号留空时从通讯所用 PC 和 PLC 的 IPv4 末段取值。如现场采用指定节点号，在设备配置里填入。`real_word_order` 沿用 `low_high`，现场可按 PLC REAL 字序修改。调角极性在 `config/process.json` 配置。反拖方向字用 1 表示 CW、−1 表示 CCW，`plc_drag_direction` 可指定与采集相序独立的 PLC 方向。[欧姆龙 FINS/UDP 手册](https://www.ia.omron.com/sysmac/data/pdf/w506-e1-31_nx_nx1p_nj.pdf#page=175)

## 启动与自检

采集需要 LabJack 的 LJM 系统驱动。依赖记录在 requirements.txt，支持原 PyCharm Python 3.9 解释器及 Windows Python 3.12 解释器。

在 PyCharm 运行 main.py。Windows 可双击 启动上位机.bat，或使用项目内解释器。

    .\.venv\Scripts\python.exe main.py

运行现有单元测试。

    .\.venv\Scripts\python.exe -m unittest discover -s tests -v

实测双向回归从本地 `tests/fixtures/16MP2-24V` 读取四对 NPZ，例如正转 `025.npz` 和反转 `025R.npz`，其余编号为 032、033、036。该目录属于本地采集资料，缺少它时测试会跳过实测样本回归。

代码按 ui/、drivers/、services/、workers/、models/ 分层。
