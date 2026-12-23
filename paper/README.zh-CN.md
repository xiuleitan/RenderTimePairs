# 跨版本渲染耗时预测

[English](README.md) · [数据集](../README.zh-CN.md) · [预测器](src/predictor.py) · [表 3 参考值](expected/table3.csv)

本目录对应论文 *Limited-Priority Scheduling with Cross-Revision Runtime Prediction for Shared GPU Rendering Clusters* 第 7.2 节的离线预测实验，包括 Full、Simplified 和 9 个对比方法。复现只需仓库中的计时表和普通 CPU，无需下载图片、安装 Blender 或配置 GPU。

## 复现表 3

克隆仓库或解压 [GitHub ZIP](https://github.com/xiuleitan/RenderTimePairs/archive/refs/heads/main.zip) 后，在仓库根目录使用 Python 3.12 运行以下命令。

```sh
cd paper
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python reproduce.py --experiment prediction
```

Windows 用户可以在 PowerShell 中使用 `py -3.12 -m venv .venv` 创建环境，再运行 `.venv\Scripts\Activate.ps1` 激活。唯一的外部依赖是 NumPy 2.3.5，安装后可离线复现。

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

## 实验协议和输出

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

[expected/](expected/) 中的两份文件保存论文里保留两位小数的数值，仅用于运行结束后的核验。Git 忽略自动生成的结果和本地环境。

## 引用与许可

使用测量数据时请引用 [RenderTimePairs v1.0.0](https://doi.org/10.5281/zenodo.25240203)，使用预测代码时请同时记录 Git 提交号。预测程序和配套说明采用 [MIT 许可证](LICENSE)，[数据集许可](../LICENSE) 保持 CC BY 4.0。
