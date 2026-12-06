"""Regression checks for task spawning and live output, without downloads."""
import asyncio
import json
import unittest
from unittest.mock import AsyncMock, patch

from web import server


class WebTaskRunnerTests(unittest.IsolatedAsyncioTestCase):
    async def test_one_process_streams_logs_and_completion(self):
        for returncode in (0, 1):
            with self.subTest(returncode=returncode):
                process = AsyncMock()
                process.pid = 12345
                process.stdout.readline.side_effect = [
                    "正在提取 task_id=test-task\n".encode("utf-8"),
                    b"finished\n",
                    b"",
                ]
                process.wait.return_value = returncode
                with patch.object(server.asyncio, "create_subprocess_exec", return_value=process) as spawn:
                    response = await server.create_task(server.CreateTaskRequest(url="test-url", max_items=5))
                    handle = server.TASKS[response["task_id"]]
                    queue = asyncio.Queue()
                    handle.subscribers.add(queue)
                    for _ in range(100):
                        if handle.finished:
                            break
                        await asyncio.sleep(0)
                    self.assertTrue(handle.finished)
                    self.assertEqual(handle.returncode, returncode)
                    self.assertEqual(handle.dce_task_id, "test-task")
                    spawn.assert_awaited_once()
                    self.assertEqual(len(handle.lines), 2)
                    events = []
                    while not queue.empty():
                        events.append(queue.get_nowait())
                    self.assertEqual([e["event"] for e in events], ["log", "log", "done"])
                    self.assertEqual(json.loads(events[-1]["data"])["returncode"], returncode)
                server.TASKS.pop(response["task_id"], None)


if __name__ == "__main__":
    unittest.main()
