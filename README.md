# DCE-001：抖音内容提取

输入一个抖音博主主页链接，程序会获取可访问的视频、提取音频、在本地转写，并为每条视频生成简体中文、连续正文形式的 Markdown 文档。

当前版本：`DCE-001-A04` / `0.4.0`  
支持命令行和本地 Web 工作台。

## 快速开始

需要 Python 3.9+。建议使用独立虚拟环境。

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e .
Copy-Item .env.example .env
```

在 `.env` 中填写 `DOUYIN_COOKIE=你的抖音 Cookie`。Cookie 只保存在本地，不要提交、截图或写入项目文档。

基础安装可以使用 CPU。先检查环境，再用 5 条视频验证：

```powershell
python -m dce_001 --doctor --device cpu
python -m dce_001 --url "博主主页链接" --device cpu --model-size tiny --max-items 5
```

此仓库的 `config.toml` 默认指向 `models/turbo`。如果没有本地模型，请注释掉 `[model]` 下的 `path`，让程序按模型名称下载。

### Web 工作台

在项目根目录安装界面依赖，再启动服务：

```powershell
python -m pip install -e ".[web]"
python -m web
```

打开 [本地工作台](http://127.0.0.1:8000/app)。Windows 下也可双击 `open-web-ui.cmd` 启动并打开页面。

### NVIDIA GPU 高速模式

GPU 不是基础安装的隐含前提。Windows 和 Linux 可通过可选依赖安装
CUDA 12 的 cuBLAS、CUDA Runtime 和 cuDNN 9：

```powershell
python -m pip install -e ".[gpu]"
python -m dce_001 --doctor --device cuda
```

`--doctor` 必须显示“结论: 可运行”后再启动长任务。NVIDIA 驱动仍需由
操作系统正确安装；项目不会捆绑驱动或依赖某台电脑的系统 DLL。

高速验证：

```powershell
python -m dce_001 --url "博主主页链接" --device cuda --model-size turbo --compute-type int8_float16 --beam-size 1 --no-cpu-fallback --max-items 5
```

确认正常后处理主页中当前可获取的全部视频：

```powershell
python -m dce_001 --url "博主主页链接" --max-items 5
```

> 将上条命令的 `--max-items 5` 删除即可处理全部可获取视频。

## 常用操作

```powershell
# 查看版本
python -m dce_001 --version

# 检查当前配置对应的运行环境（不需要 URL 或 Cookie）
python -m dce_001 --doctor

# 查看本地已有任务
python -m dce_001 --list-tasks

# 自动继续该博主最近一个未完成任务
python -m dce_001 --url "博主主页链接" --resume-latest

# 按任务编号继续
python -m dce_001 --url "博主主页链接" --task-id "任务编号"

# 使用更快、更省资源的模型
python -m dce_001 --url "博主主页链接" --device cpu --model-size tiny

# 使用已下载的离线模型，不依赖某个固定项目目录
python -m dce_001 --doctor --model-path "本地模型目录"
python -m dce_001 --url "博主主页链接" --model-path "本地模型目录"
```

`--resume-latest` 只会寻找未完成任务；如果此前任务已经成功结束，程序会提示没有可恢复任务。

## 输出内容

每次运行会生成：

```text
output/<task_id>/
├─ <视频ID>.md
├─ <视频ID>.md
└─ task_index.md

state/<task_id>.json
logs/dce-001.log
```

单条视频文档包括标题、发布日期、点赞数、评论数和一整段语音转文字正文，不输出逐句时间戳。`task_index.md` 汇总本次任务的成功、失败和对应文档。

## 配置

`config.toml` 管理默认参数：

- `model.size`：转写模型，默认 `small`
- `model.device`：`cuda` 或 `cpu`
- `model.path`：可选的本地模型目录；未设置时按模型名称下载和缓存
- `model.cuda_path`：可选的 CUDA 根目录或 `bin` 目录
- `model.compute_type`：GPU/CPU 计算方式
- `fetch.timeout_seconds`：内容获取超时
- `fetch.max_retries`：网络错误重试次数
- `fetch.max_items`：可选的视频数量上限
- `output.base_dir`：Markdown 输出目录
- `state.dir`：断点状态目录

命令行参数会覆盖配置文件。也可通过 `WHISPER_DEVICE`、
`WHISPER_MODEL_PATH`、`DCE_CUDA_PATH` 等环境变量配置。

项目会自动发现 `pip install ".[gpu]"` 安装在虚拟环境中的 NVIDIA
运行库，并在 Windows 上注册 DLL 搜索目录。若 CUDA 预检失败：

- 默认在任务开始前降级为 CPU `int8`，不会让几百条视频逐条失败。
- 使用 `--no-cpu-fallback` 时会立即停止并提示运行 `--doctor`。

## 已知边界

- 抖音页面和接口变化后，依赖的 F2 获取模块可能需要升级或适配。
- Cookie 会过期；出现鉴权问题时需要重新获取。
- “全部视频”指主页当时可被当前账号和工具正常访问的视频，不保证包含私密、删除、地区限制或平台拒绝返回的内容。
- 首次按模型名称转写会从 Hugging Face 下载并缓存模型；离线环境请显式使用 `--model-path`。
- GPU 模式要求受支持的 NVIDIA 驱动；Python 可选依赖只提供用户态运行库。

## 项目资产

- [PROJECT.md](PROJECT.md)：人和 AI 对项目的共同理解
- [LEARNINGS.md](LEARNINGS.md)：经过验证的经验和待确认的学习点
- [manifest.yaml](manifest.yaml)：AI 可快速读取的项目清单
- [reusable/README.md](reusable/README.md)：可复用模块目录
- [evidence/latest_test.json](evidence/latest_test.json)：最近一次测试证据

## 合规与安全

只处理你有权访问和使用的内容，并遵守平台规则及相关法律。项目不会绕过私密权限；`.env` 已被 `.gitignore` 排除。
