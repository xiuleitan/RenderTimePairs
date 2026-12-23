# 跨版本耗时预测与有限优先调度

[English](README.md) · [数据集](../README.zh-CN.md) · [复现实验](#复现实验) · [预测器](src/predictor.py) · [调度器](src/scheduler.py) · [五节点记录](prototype/README.zh-CN.md)

本目录提供论文 *Limited-Priority Scheduling with Cross-Revision Runtime Prediction for Shared GPU Rendering Clusters* 的算法实现、复现实验和五节点原型测量记录。使用 CPU 即可从仓库中的 CSV 重算预测与仿真结果、核验真机记录。无需安装 Blender 或下载图片。

## 安装环境

克隆仓库或解压 [GitHub ZIP](https://github.com/xiuleitan/RenderTimePairs/archive/refs/heads/main.zip) 后，在仓库根目录使用 Python 3.12 运行以下命令。

```sh
cd paper
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
```

Windows 用户可以在 PowerShell 中使用 `py -3.12 -m venv .venv` 创建环境，再运行 `.venv\Scripts\Activate.ps1` 激活。唯一的外部依赖是 NumPy 2.3.5，安装后可离线复现。

## 复现实验

在 `paper/` 目录下运行 `python reproduce.py --experiment NAME`，把 `NAME` 换成下表中的实验名，即可单独运行。以下命令会运行全部实验及扩展检查。`--workers` 指定并行回放独立队列的 CPU 进程数，默认使用一个进程。

```sh
python reproduce.py --all --workers 4
```

快速检查可运行 `python reproduce.py --all --quick --workers 2`。快速模式减少抽样和队列数量，跳过全量随机实验的数值对照，仍会核验全部四轮真机记录。完整结果写入 `outputs/NAME/`，与快速检查的输出分开。重复运行会更新该实验生成的文件。

| 论文位置 | 实验名 | 主要输出 |
| --- | --- | --- |
| 表 1、图 1–2 | [dataset](experiments/dataset.py) | `table1.csv`、`job_minutes.csv`、`shared_means.csv`、`figure1.svg`、`figure2.svg` |
| 表 3 | [prediction](experiments/prediction.py) | `table3.csv`、`zero_feedback.csv`、`matched.csv` |
| 图 4 | [bridge](experiments/bridge.py) | `figure4.svg`、`figure4.csv`、`bridge_contrasts.csv` |
| 表 4 | [coverage](experiments/coverage.py) | `table4a.csv`、`table4b.csv`、`coverage_runs.csv` |
| 表 5 | [scheduling](experiments/scheduling.py) | `table5.csv`、`pooled.csv`、`example_blocks.csv` |
| 表 6、图 5 | [individual](experiments/individual.py) | `table6a.csv`、`table6b.csv`、`individual_runs.csv`、`figure5.svg` |
| 表 7、图 6 | [ablation](experiments/ablation.py) | `table7.csv`、`contrasts.csv`、`ablation_runs.csv`、`figure6.svg` |
| 表 8、图 7 | [scalability](experiments/scalability.py) | `table8a.csv`、`table8b.csv`、`table8c.csv`、`scaling.csv`、`figure7.svg` |
| 第 7.7 节扩展负载实验 | [sensitivity](experiments/sensitivity.py) | `sensitivity_runs.csv`、`sensitivity.csv`、`sensitivity_paired.csv` |
| 第 7.3、7.7 节计时 | [timing](experiments/timing.py) | `timing.csv`、`timing_predictors.csv` |
| 表 9 | [prototype](experiments/prototype.py) | `table9.csv`、`calibrated.csv`，详见[五节点测量说明](prototype/README.zh-CN.md) |

表 2 汇总上述实验脚本采用的设置。图 3 是调度架构示意图。数据图由重算结果生成可编辑的 SVG，具体字形取决于本机安装的字体。

### 如何核对各组结果

- **预测与调度**。图 4 固定提供者的优先资格，对比 8 种预测方法。仅在明确选择 Oracle-V 对照时读取提供者未来的渲染调用耗时。启动和其他开销仍在线估计。剩余工作量误差只统计有多个候选作业的竞争时刻。配对自助抽样将同一名单、同一共享分配的两档负载视为一组。
- **个体回报**。固定其他作业的选择，对 35 个提供者分别在两档负载下改变一个作业的历史与优先资格。比较它隐藏历史、只共享不获优先和共享并获优先的完成时间。绝对差不超过 0.01 分钟算持平。每个受损作业的补偿最多计入其因共享增加的时间。
- **机制与公平对照**。[策略开关](src/rules.py)对应 A、B 各项对照、三档老化时间常数，以及移除普通分块竞争上限的 X1–X5。全量包含 6,560 次主对照和 1,600 次上限检查。表 7 中相对 H0 和 B1 的百分比针对全队，相对 B2 的百分比针对提供者。
- **混合队列**。表 8(a) 使用 73 个作业，(b) 和 (c) 使用 146 次提交，每次提交都有独立的预测器状态。C/S 时间只统计原名单中的非提供者，即使在全共享对照下也保持分组。扩展实验跨名单复用 H0、H100 和 B1 的轨迹，6,460 次混合回放得到 7,060 条评估记录。加上 270 次单工程对照，共计 6,730 次正式回放。另有 780 次较轻负载回放。
- **运行计时**。本机的预测与调度耗时受硬件、Python 环境和计时代码影响。单进程测试会对照[原始计时记录](expected/serial_timing.csv)中的派发块数。测量延迟时建议避免其他高负载任务。

## 复现表 3

```sh
python reproduce.py --experiment prediction
```

脚本先校验计时表，再重新计算预测结果，最后将结果保留两位小数与论文对照。有差异时程序报错退出。全部通过时，程序会报告**表内 132 个数值和零反馈下 33 个数值**均吻合。以 Full 为例，开发集随机观测 2 帧后的逐帧 NMAE 为 **3.27%**，测试集顺序观测 4 帧后为 **9.81%**。

在 `paper/` 下还可以运行快速检查和单元测试。

```sh
python reproduce.py --quick
python -m unittest discover -s tests
```

快速检查只使用种子 0，核对零反馈误差，输出写入 `outputs/quick/`。复现表 3 的随机抽帧结果请运行完整命令。

## 单独使用预测器

[Full 和 Simplified](src/predictor.py) 只依赖 Python 标准库。输入为帧号和以秒计的渲染调用耗时。构造旧版历史和提供新版反馈时，分别排除两个进程的首帧。

```python
from src.predictor import AmplitudeResidualPredictor

old = {102: 10.0, 103: 30.0, 104: 20.0}
model = AmplitudeResidualPredictor(old, [102, 103, 104], mode="learned")
ticket = model.snapshot([102])  # 派发时保存预测状态
model.observe({102: 20.0}, saved_predictions=ticket)  # 完成后提供实测值
print(model.predict([103, 104]))  # {103: 60.0, 104: 40.0}
```

Full 使用 `mode="learned"`，根据派发时保存的偏差和后续反馈更新幅度系数，正则化系数为 0.01，先验取已配对帧的新旧耗时总和之比。Simplified 使用 `mode="ratio"`，直接以该比值控制旧曲线的偏差幅度。若派发与完成之间收到其他帧的反馈，仍须使用原来保存的快照。

[对比方法](src/baselines.py)包括单父源分层克里金法（[HK](src/kriging.py)）、单参考 TimeLink 变体（TL）、全局比例校准（GR）、残差插值（RI）、新版插值（NI）、新版在线均值（NM）、仿射校准（AC）、旧版同帧复用（FR）和旧版均值（PM）。

## 预测实验协议和输出

[数据读取程序](src/data.py)从 `pairs.csv`、`runs.csv` 和 `frames.csv` 读取原始划分与 `render_call_s` 字段，分别剔除新旧进程首帧。NI 和 NM 在没有新版反馈时，从同一工程的开发集旧版记录中排除目标镜头所在序列，先求各镜头的平均耗时，再依次取序列内和序列间的中位数。

[实验脚本](experiments/prediction.py)持有完整的新版计时，按以下两种顺序逐帧向预测器提供实测反馈。

- **随机插值**。对 46 个开发集版本对，分别用种子 0–29 计算 `topic2-d-feedback-v1|pair_id|seed|frame` 的 SHA-256，按结果给共同普通帧排序。从 2、4、8 中选择不超过共同普通帧数 25% 的最大值，按此数量取出反馈帧。各档观测使用同一批反馈帧的前几帧，剩余的共同普通帧固定用于评估。先对同一版本对的多次抽样取均值，再对各档的 46、42、36 个合格版本对等权平均。
- **顺序外推**。按帧号依次揭示新版前 0、2、4、8 个普通帧的耗时，在其余全部普通帧上评估，包括旧版没有对应记录的帧。表 3 使用全部 73 个测试对。下一块最多取连续的 `max(2, ceil(N / 20))` 帧，遇到帧号跳跃时提前结束。N 为包含进程首帧的新版请求帧数。
- **误差指标**。逐帧 NMAE 将各帧绝对误差之和除以实测耗时总和。下一块与剩余工作量的误差将预测总耗时与实测总耗时之差取绝对值，再除以实测总耗时。结果均以百分比报告，只计算渲染调用耗时。

完整复现会向 `outputs/prediction/` 写入五个 CSV 文件。重复运行会更新相应的输出文件。

| 文件 | 内容 |
| --- | --- |
| `table3.csv` | 表 3 的未舍入结果，随机观测 2 帧时另列两个工程的结果 |
| `zero_feedback.csv` | 各方法在零反馈下的逐帧、下一块与剩余工作量误差 |
| `prefix_pairs.csv` | 两个集合中各版本对、方法和反馈数量的顺序预测误差 |
| `random_pairs.csv` | 每个版本对在多次随机抽样上的平均误差 |
| `matched.csv` | 表 3 后讨论的开发集对照，只在两种顺序均未观测的帧上评估 |

[expected/](expected/) 中的文件用于数值核验，FP 实测结果的舍入规则见[五节点说明](prototype/README.zh-CN.md)。Git 忽略自动生成的结果和本地环境。

## 复现表 5

按上文安装依赖后，在 `paper/` 下执行第一条命令即可完整复现。第二条命令只取每条队列的第一份共享名单，供快速检查。

```sh
python reproduce.py --experiment scheduling
python reproduce.py --experiment scheduling --quick
```

[实验脚本](experiments/scheduling.py)使用[73 个作业的固定到达时间](workloads/arrivals.csv)，分成 4 份名单，分别在低、高两档负载下模拟 5 张 GPU。每份名单生成 20 组历史共享分配。脚本将工程名、名单名、到达种子和重复编号 1–20 代入 `history-availability-v1|project|roster|seed|repeat`，以 SHA-256 摘要的前 64 位为种子打乱作业编号。排列中的前 `floor(N/2)` 个作业提供旧版历史。同一份名单的两档负载使用相同的共享分配。

8 条队列与 20 组分配组成 160 组实验。每组分别运行 H1 和 6 种优先配置。H0-SRPT 隐藏全部旧版历史，因此每条队列只需运行一次 H0 作为共同基线。作业完成时间（JCT）等于完成时刻减去到达时刻。先计算每组相对于匹配基线的改善百分比，再在各组间等权平均。

| 策略 | 派发规则 |
| --- | --- |
| H0-SRPT | 对所有作业隐藏旧版历史，优先选择预估剩余 GPU 工作量最小的作业。 |
| H1 | 给提供历史的作业使用 Full 预测器，所有作业权重均为 1。 |
| FP | 将历史提供者的预估剩余工作量除以优先权重后排序。 |
| LP-Orig | 将原先排在首位的作业的预估剩余工作量除以 GPU 数量，作为本次超越的占卡预算。选取预算内最长的合法连续前缀，若无可行前缀则让行。 |
| LP-Full | 在 LP-Orig 基础上，为被超越且尚未开工的作业保留下次派发机会。对其中尚无历史和反馈的作业先派短块，在收到首个普通帧反馈前，若有其他候选作业则暂缓向它追加 GPU。 |

[调度器](src/scheduler.py)只能看到已提交的帧号、允许使用的旧版耗时、开发集先验和已完成帧的反馈。[离散事件模拟器](src/simulator.py)持有新版真实计时，先从原始记录扣除首帧额外开销，再为每个派发块计入一次进程准备和首帧额外开销。同一时刻先处理完成事件，再接收新作业，最后按 GPU 编号从小到大派发。每块派发时保存预测快照。块首帧用于更新辅助开销，后续普通帧还会更新耗时预测器。

完整实验会核对[表 5 的 14 行](expected/table5.csv)和[表注中的汇总结果](expected/table5_pooled.csv)。权重为 2 时，LP-Full 相对 H0-SRPT 的平均 JCT 降低 **5.24%**。160 组中有 138 组整体受益，其中 125 组的提供者平均 JCT 相对 H1 也有改善。快速检查使用的样本更少，均值会有差异，输出写入 `outputs/scheduling_quick/`。

| `outputs/scheduling/` 下的文件 | 内容 |
| --- | --- |
| `table5.csv` | 分负载、策略和权重的汇总结果。P95 在每组内用最近秩计算。停顿时间仅统计开工后没有活动块的时段。 |
| `pooled.csv` | 两档负载等权汇总的结果及改善组数 |
| `runs.csv` | 1,120 条策略对照记录，含对应的 H0 均值、GPU 忙碌时间和块数 |
| `jobs.csv` | 每个作业的到达、首次派发、完成、等待、停顿和 JCT，单位为秒 |
| `example_blocks.csv` | Singularity B 高负载下第 1 组、权重 2 的 LP-Full 逐块派发记录。预算仅约束超越行为，按派发时的预测占卡时间判定。 |

提供者收益以 H1 为基准。提供者总节省时间为正时，`gamma` 为无历史作业合计增加的 JCT 除以提供者合计节省的 JCT，二者均相对 H1 计算。汇总时只对有定义的比值取中位数。

### 单独回放一条队列

在 `paper/` 下运行以下示例，可以查看第一次派发决策和以分钟计的平均 JCT。

```python
from experiments.scheduling import arrivals, queues
from src.scheduler import Config
from src.simulator import load_traces, simulate

level, name, roster = next(queues())
batch = arrivals(level, name, roster, repeat=1)
result = simulate(load_traces(), batch, Config("LP-Full", weight=2, gpus=5))
print(result.blocks[0].dispatch)
print(round(result.mean_jct_s / 60, 2))  # 40.34
```

## 引用与许可

使用测量数据时请引用 [RenderTimePairs v1.0.0](https://doi.org/10.5281/zenodo.25240203)，使用论文代码时请同时记录 Git 提交号。论文代码和配套说明采用 [MIT 许可证](LICENSE)，[数据集许可](../LICENSE) 保持 CC BY 4.0。
