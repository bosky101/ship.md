from __future__ import annotations

import json
import subprocess


class PromptCancelled(RuntimeError):
    pass


class MacPromptProvider:
    def ask_folder_metadata(self, folder_name: str) -> tuple[str, str | None]:
        location = self.ask_text(
            title='ship.md folder registration',
            prompt=f'Enter location for folder {folder_name}:',
            default='warehouse-a',
        )
        email = self.ask_text(
            title='ship.md folder registration',
            prompt=f'Enter email for notifications for folder {folder_name}:',
            default='',
        )
        return location.strip(), email.strip() or None

    def ask_text(self, title: str, prompt: str, default: str = '') -> str:
        script = f"""
        set dialogResult to display dialog {json.dumps(prompt)} with title {json.dumps(title)} default answer {json.dumps(default)} buttons {{"Cancel", "OK"}} default button "OK"
        return text returned of dialogResult
        """
        completed = subprocess.run(
            ['osascript', '-e', script],
            capture_output=True,
            text=True,
            encoding='utf-8',
            errors='replace',
        )
        if completed.returncode != 0:
            raise PromptCancelled(completed.stderr.strip() or 'Prompt was cancelled')
        return completed.stdout.strip()

    def notify_local(self, title: str, message: str) -> None:
        script = f'display notification {json.dumps(message)} with title {json.dumps(title)}'
        subprocess.run(
            ['osascript', '-e', script],
            capture_output=True,
            text=True,
            encoding='utf-8',
            errors='replace',
            check=False,
        )
