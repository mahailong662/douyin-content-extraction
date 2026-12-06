# DCE-001 可复用“铲子”

这些能力已经在项目内实现，可以被后续 Python 项目直接导入。当前以 `dce-001` 包为载体，尚未拆成独立发布包。

## DCE-001-SHV-001：抖音内容获取适配器

- 入口：`dce_001.m02_douyin_fetcher.F2DouyinFetcher`
- 用途：把博主 `sec_uid` 转换为统一的 `MediaItem` 列表。
- 已封装：F2 参数、数量限制、超时和重试配置。
- 边界：依赖有效 Cookie、F2 版本和抖音当前接口。

```python
from dce_001.m02_douyin_fetcher import F2DouyinFetcher

fetcher = F2DouyinFetcher(max_items=5, request_timeout=30, max_retries=0)
items = fetcher.get_list(sec_uid, cookie)
```

不要在示例、测试或日志中写入真实 Cookie。

## DCE-001-SHV-002：远程媒体音频解码

- 入口：`dce_001.m03_audio_decoder.download`
- 用途：下载远程媒体并输出转写模块可读取的本地音频文件。
- 边界：需要可访问的媒体地址和足够的临时磁盘空间。

## DCE-001-SHV-003：本地 Whisper 转写器

- 入口：`dce_001.m04_transcriber_faster_whisper.FasterWhisperTranscriber`
- 用途：将本地音频转换为统一的带起止时间文本段。
- 特点：优先使用配置的计算方式，GPU 不可用时具备 CPU 降级路径。

```python
from dce_001.m04_transcriber_faster_whisper import FasterWhisperTranscriber

transcriber = FasterWhisperTranscriber(compute_type="float16", vad_filter=True)
segments = transcriber.transcribe(audio_path, model_size="small")
```

## 复用规则

- 先在新项目里通过公开入口导入，不要直接复制内部实现。
- 新项目若修改接口，应增加自己的适配层，避免反向破坏 DCE-001。
- 复用前阅读对应模块的输入、输出、异常和外部依赖。
- 只有经过新场景验证后，才能把“可参考”升级为“稳定复用”。
