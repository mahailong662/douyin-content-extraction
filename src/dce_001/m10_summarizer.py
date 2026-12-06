"""M10 - AI 视频内容总结.

调用 DeepSeek API 对逐字稿文本进行结构化摘要.
"""

from __future__ import annotations

import json
import urllib.request
from typing import Optional


class Summarizer:
    """DeepSeek API 总结器.

    输入: 视频逐字稿全文
    输出: 结构化中文摘要 (核心观点 + 要点列表)
    """

    def __init__(
        self,
        api_key: str,
        model: str = "deepseek-chat",
        max_tokens: int = 800,
        temperature: float = 0.7,
        timeout: int = 60,
    ) -> None:
        self._api_key = api_key
        self._model = model
        self._max_tokens = max_tokens
        self._temperature = temperature
        self._timeout = timeout

    @property
    def available(self) -> bool:
        """API Key 是否已配置."""
        return bool(self._api_key)

    def summarize(self, transcript: str, title: str = "") -> str:
        """生成视频内容摘要.

        Args:
            transcript: 逐字稿全文
            title: 视频标题（可选，帮助 AI 理解上下文）

        Returns:
            中文摘要文本。API 未配置时返回空字符串。
        """
        if not self.available:
            return ""

        if not transcript or not transcript.strip():
            return "（未识别到有效语音内容，无法生成摘要）"

        # 截断过长文本 (deepseek-chat context 够用，但控制成本)
        text = transcript[:8000]

        prompt = self._build_prompt(text, title)
        system = (
            "你是一个专业的内容总结助手。"
            "你的任务是将视频逐字稿提炼为简洁、准确的中文摘要。"
            "摘要应包含：1) 一句话概括核心主题，2) 3-5 个要点。"
            "只返回摘要内容，不要加任何前缀说明。"
        )

        try:
            result = self._call_api(system, prompt)
            return result
        except Exception:
            return ""

    def _build_prompt(self, transcript: str, title: str) -> str:
        title_hint = f"视频标题：{title}\n\n" if title else ""
        return (
            f"{title_hint}请对以下视频逐字稿进行总结：\n\n"
            f"{transcript}\n\n"
            f"请用简洁中文总结，先一句话概括核心观点，再列出 3-5 个要点。"
        )

    def _call_api(self, system: str, prompt: str) -> str:
        url = "https://api.deepseek.com/v1/chat/completions"
        body = {
            "model": self._model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": prompt},
            ],
            "max_tokens": self._max_tokens,
            "temperature": self._temperature,
            "stream": False,
        }
        data = json.dumps(body).encode("utf-8")

        req = urllib.request.Request(
            url,
            data=data,
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self._api_key}",
            },
            method="POST",
        )

        with urllib.request.urlopen(req, timeout=self._timeout) as resp:
            result = json.loads(resp.read().decode("utf-8"))

        choices = result.get("choices", [])
        if choices:
            content = choices[0].get("message", {}).get("content", "")
            return content.strip()
        return ""


__all__ = ["Summarizer"]
