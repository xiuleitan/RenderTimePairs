# RenderTimePairs

[English](README.md) · [下载 ZIP](https://github.com/xiuleitan/RenderTimePairs/archive/refs/heads/main.zip) · [逐帧计时](frames.csv) · [Python 示例](examples/compare.py)

![119 对版本、238 次主运行、22,319 条逐帧计时](figures/summary.svg)

**动画镜头跨版本逐帧渲染耗时数据集**

同一镜头修改后，旧版的渲染耗时还能在多大程度上预测新版？RenderTimePairs 收录了 Blender Studio 的 [Charge](https://studio.blender.org/projects/charge/) 和 [Singularity](https://studio.blender.org/projects/singularity/) 两个动画工程的 **119 对版本、22,319 条逐帧计时**。每个镜头选取两个历史版本，在同一块 NVIDIA RTX A6000 上分别渲染。四份 CSV 已包含全部正式主运行计时，无需安装 Blender 即可分析。

## 同一个镜头的两个版本

| 参考旧版 · r3205 | 目标新版 · r3206 |
| :---: | :---: |
| ![Charge 镜头 070_0080 旧版第 101 帧](figures/D04-old-r3205-f0101.jpg) | ![同一镜头新版第 101 帧](figures/D04-new-r3206-f0101.jpg) |
| 第 101 帧 · **649.94 秒** | 第 101 帧 · **193.74 秒** |

在 *Charge* 的 `D04` 中，新版首帧更快。接下来的 51 帧却恰好相反，每帧平均墙钟时间从 **86.53 秒增加到 163.86 秒**。数据保留每个进程的首帧标记，便于单独研究启动效应。

![D04 和 S-D08 实测逐帧墙钟时间。蓝色实线为旧版，橙色虚线为新版。](figures/traces.svg)

两图都包含首帧，横轴为帧号，纵轴为秒，各图刻度不同。两个版本之间可能同时发生多项修改，不能把耗时差异直接归因于某一个改动。

## 下载和使用

| 文件 | 记录数 | 内容 |
| --- | ---: | --- |
| [pairs.csv](pairs.csv) | 119 | 工程、序列、镜头、SVN 修订号、划分、帧重叠情况与修改标签 |
| [runs.csv](runs.csv) | 238 | 每个版本端一次主运行的准备和加载时间、渲染配置与软硬件环境 |
| [frames.csv](frames.csv) | 22,319 | 帧号、执行顺序、进程首帧标记、各项计时、输出字节数与完成状态 |
| [exclusions.csv](exclusions.csv) | 6 | 未纳入正式数据的候选版本对及排除原因 |

[下载并解压仓库](https://github.com/xiuleitan/RenderTimePairs/archive/refs/heads/main.zip)，进入解压后的目录运行以下命令。[示例脚本](examples/compare.py)只使用 Python 3 标准库。

```sh
python3 examples/compare.py D04
python3 examples/compare.py S-D08 --metric render_call_s
python3 examples/compare.py S-D17 --csv > aligned.csv
```

第一条命令按版本比较逐帧墙钟时间，第二条比较渲染调用时间，第三条按帧号导出新旧版对照表，缺失的一侧留空。运行 `python3 examples/plot_examples.py` 可重建上方曲线图。校验四份 CSV 时，macOS 使用 `shasum -a 256 -c SHA256SUMS`，Linux 使用 `sha256sum -c SHA256SUMS`。校验值见 [SHA256SUMS](SHA256SUMS)。

## 帧号怎样对应

表格采用 UTF-8 编码。请把镜头编号读成字符串，保留前导零。用 `(pair_id, role, revision)` 将逐帧表与运行表关联。`old` 和 `new` 按历史版本先后区分，与实际渲染顺序无关。比较新旧版本时用 `(pair_id, frame)` 对齐。

**有 6 对的帧范围不同。** 例如 `S-D17` 两端都是 625 帧，旧版范围为 101–725，新版为 1–625，实际只有 525 个共同帧号。全数据集有 11,031 个共同位置，另有旧版独有 121 条、新版独有 136 条。帧号相同只表示编号对应，画面内容可能不同。

若比较共同非首帧上的预测误差，先分别去掉两个进程的首帧，再取交集。回放完整作业时需要保留新版全部帧。

## 计时口径

| 字段 | 含义 |
| --- | --- |
| `frame_set_s` | 切换至指定帧的时间 |
| `render_call_s` | Blender 渲染调用耗时，含调用内发生的合成及输出 |
| `frame_wall_s` | 从切帧准备前到渲染调用返回的逐帧墙钟时间，已含切帧和渲染调用 |
| `metadata_s` | 在逐帧计时结束后另行测量的元数据采集时间 |
| `preparation_s` | 从监控程序记录的运行开始到首帧开始的时间，已含场景加载时间 `load_s` |
| `blender_process_wall_s` 和 `job_wall_s` | 分别为 Blender 进程和整次采集运行的墙钟时间 |

时间单位为秒。执行顺序从 0 开始。首帧计时保留原值。238 次主运行的 `frame_wall_s` 累计约 **1,455.71 小时**，不含帧计时之外的准备、验收、传输和排队时间。

[运行表](runs.csv)还记录采样设置、通过校验的图像数量和告警标记。`frames_jsonl_sha256` 标识每次运行的原始计时文件。原采集保留了资源和图层差异，图像通过解码检查仍可能存在资产缺失或暗场。

<details>
<summary>按连续块回放时如何计入初始化开销</summary>

用 `C[i]` 表示进程内执行顺序为 `i` 的 `render_call_s`，用 `max(0, C[0] - C[1])` 估计首帧调用的额外开销。先从原始首帧的渲染调用和墙钟时间中各扣除一次这笔开销。再为每个模拟块计入一次这笔开销和 `preparation_s`。若整段只执行一个块，总耗时应等于 `preparation_s + sum(frame_wall_s)`。这里采用的是调度回放中的工程近似，CSV 保留原始实测值。

</details>

## 数据划分与评估

| 划分 | Charge 版本对 | Singularity 版本对 | 主运行 | 逐帧记录 |
| --- | ---: | ---: | ---: | ---: |
| 开发 | 29 | 17 | 92 | 7,999 |
| 测试来源 | 34 | 39 | 146 | 14,320 |
| **合计** | **63** | **56** | **238** | **22,319** |

- **筛选。** 从 125 个候选中排除开发 4 对、测试 2 对。开发中有两对因帧耗时过长而人工停止。测试阶段按版本端计算，完成至少 5 帧后，若含首帧的累计平均逐帧墙钟时间严格超过 1,800 秒，则按长帧规则停止并排除整对。部分轨迹、试渲和额外重复不计入主表。
- **评价范围。** 测试来源包括先期 56 对，以及后续评价协议冻结时尚无登记运行的 11 对和已在采集的 6 对。该协议的前瞻主范围仅含 11 对。后续对全部 73 对的补充分析复用了已见数据。
- **样本关系。** 开发和测试镜头不重叠，但可能共享序列、资产和依赖。同次运行的逐帧记录存在相关性。
- **在线回放。** 策略只读取新版帧清单、协议允许的参考历史和已经完成的新版反馈。未执行帧的真实时间及修改标签不提供给在线决策。复现队列实验还需作业到达流、调度策略和模拟器配置。

## 来源和署名

这些计时来自历史制作版本的实际渲染。上面的两张 JPEG 是 *Charge* 镜头 `070_0080` 第 101 帧的随附预览，已移除文件内部元数据。完整图库、场景文件与内部日志单独保存。

*Charge* 和 *Singularity* 由 Blender Studio 制作，(CC) Blender Foundation | [studio.blender.org](https://studio.blender.org/)。原作使用条件见 [Blender Studio 复用说明](https://studio.blender.org/remixing/) 和 [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)。上述署名适用于原作素材，计时数据的许可尚未单独指定。
