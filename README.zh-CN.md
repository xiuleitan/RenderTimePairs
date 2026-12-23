# RenderTimePairs

[English](README.md) · [Zenodo 数据集](https://doi.org/10.5281/zenodo.25240203) · [下载仓库 ZIP](https://github.com/xiuleitan/RenderTimePairs/archive/refs/heads/main.zip) · [逐帧计时](frames.csv) · [Python 示例](examples/compare.py) · [数据字典（英文）](DATA_DICTIONARY.md) · [引用](#引用)

[![Zenodo DOI 10.5281/zenodo.25240203](https://zenodo.org/badge/DOI/10.5281/zenodo.25240203.svg)](https://doi.org/10.5281/zenodo.25240203) [![Data license CC BY 4.0](https://img.shields.io/badge/Data-CC%20BY%204.0-14765f)](LICENSE) [![Citation File Format 1.2.0](https://img.shields.io/badge/Citation-CFF%201.2.0-216493)](CITATION.cff)

**论文代码** · [一键复现与图表索引](paper/README.zh-CN.md) · [预测器](paper/src/predictor.py) · [调度器](paper/src/scheduler.py) · [模拟器](paper/src/simulator.py) · [真机测量](paper/prototype/README.zh-CN.md)

本仓库提供论文 *Limited-Priority Scheduling with Cross-Revision Runtime Prediction for Shared GPU Rendering Clusters* 的代码和复现材料。使用 CPU 即可重算预测、调度、机制对照和扩展性实验，生成数据图，并离线核验五节点实测结果。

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

生成的 `aligned.csv` 已在 Git 中忽略。第一条命令按版本比较逐帧墙钟时间，第二条比较渲染调用时间，第三条按帧号导出新旧版对照表，缺失的一侧留空。运行 `python3 examples/plot_examples.py` 可重建上方曲线图。校验四份 CSV 时，macOS 使用 `shasum -a 256 -c SHA256SUMS`，Linux 使用 `sha256sum -c SHA256SUMS`。校验值见 [SHA256SUMS](SHA256SUMS)。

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

时间单位为秒。执行顺序从 0 开始。首帧计时保留原值。238 次主运行的 `frame_wall_s` 累计约 **1,455.71 小时**，不含帧计时之外的准备、验收、传输和排队时间。若统计 238 次完整采集运行的墙钟总时长，按 `runs.csv` 中的 `job_wall_s` 求和，得到 **1,458.94 小时**。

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

## 引用

Tan, X., Ding, G., Wu, J., & Huang, T. (2026). *RenderTimePairs — Per-Frame Rendering Times Across Blender Shot Revisions* (Version 1.0.0) [Data set]. Zenodo. [https://doi.org/10.5281/zenodo.25240203](https://doi.org/10.5281/zenodo.25240203)

[导出 BibTeX](https://zenodo.org/records/25240203/export/bibtex) · [GitHub 引用文件](CITATION.cff)

复用本版数据时，请引用上面的版本 DOI。使用论文代码或示例脚本时，请同时注明所用的 Git 提交号。

## Zenodo 归档

[Zenodo 上的 1.0.0 版](https://zenodo.org/records/25240203) 于 2026 年 12 月 15 日发布。分析渲染耗时只需下载第一个文件。

| 文件 | 内容 |
| --- | --- |
| [RenderTimePairs.zip](https://zenodo.org/records/25240203/files/RenderTimePairs.zip?download=1) | 四份 CSV、英文说明和校验清单。四份 CSV 与本仓库逐字节一致。 |
| [RenderTimePairs-images.zip](https://zenodo.org/records/25240203/files/RenderTimePairs-images.zip?download=1) | 可选配图，共 238 张，每次运行各一张。另附帧索引、来源署名与校验清单。 |

每个版本都有独立的 DOI。查找最新版本可使用[所有版本的入口](https://doi.org/10.5281/zenodo.25240202)。

GitHub 仓库另附示例、论文代码和独立的 [Mix-10 实测记录](paper/prototype/README.zh-CN.md)。Zenodo 数据集 DOI 仅对应上面两份归档。数据集不含 Blender 原始场景、完整渲染序列、内部日志或调度实验材料。

## 许可与署名

四份 CSV、数据集原创说明文档与统计图采用[知识共享署名 4.0 国际许可协议（CC BY 4.0）](LICENSE)。可以分享、改编和商用。使用时请注明创作者，附上[许可链接](https://creativecommons.org/licenses/by/4.0/deed.zh-hans)，说明所做的修改，并保留适用的权利声明。此数据许可不涵盖 Python 程序与第三方材料。

`paper/` 中的论文代码与配套说明采用 [MIT 许可证](paper/LICENSE)。

### Blender Studio 原作

*Charge* 和 *Singularity* 由 Blender Studio 制作，(CC) Blender Foundation | [studio.blender.org](https://studio.blender.org/)。

两张 JPEG 由《Charge》镜头 `070_0080` 的两个历史版本渲染得到，均为第 101 帧，已移除文件内嵌元数据。原作素材与衍生图像适用各自的许可条款，详见 [Blender Studio 复用说明](https://studio.blender.org/remixing/)和 [Singularity 许可说明](https://studio.blender.org/projects/singularity/pages/licensing/)。标识、商标及其他第三方材料可能另有使用条件。
