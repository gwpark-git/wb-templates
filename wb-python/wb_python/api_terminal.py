"""Explicit terminal submission using prompt_toolkit's POSIX editor."""

from contextlib import contextmanager
from dataclasses import dataclass
import os
import select
import sys
import termios

from .errors import WorkbenchError, require


@dataclass(frozen=True)
class Submission:
    text: str
    command: bool = False


def terminal_colors_enabled(stream):
    return (stream.isatty() and not os.environ.get("NO_COLOR")
            and os.environ.get("TERM") not in {None, "", "dumb"})


def require_editor():
    require(sys.stdin.isatty() and sys.stdout.isatty() and os.environ.get("TERM") not in {None, "", "dumb"},
            "interactive_terminal_required", "Run chat in a VT-compatible foreground terminal.")
    try:
        import prompt_toolkit
    except ImportError:
        raise WorkbenchError("terminal_editor_missing",
                             "Install prompt-toolkit 3.0.52 in the selected API Python environment.") from None
    require(prompt_toolkit.__version__ == "3.0.52", "terminal_editor_version",
            "Use the reviewed prompt-toolkit 3.0.52 terminal editor.")


class TerminalEditor:
    def __enter__(self):
        require_editor()
        from prompt_toolkit.output import create_output

        self.output = create_output()
        self.fd = sys.stdin.fileno()
        self.original = termios.tcgetattr(self.fd)
        self.input = None
        attrs = termios.tcgetattr(self.fd)
        attrs[0] &= ~(termios.IXON | termios.IXOFF | termios.ICRNL | termios.INLCR | termios.IGNCR)
        attrs[3] = (attrs[3] | termios.ISIG) & ~(termios.ICANON | termios.ECHO | termios.NOFLSH | termios.IEXTEN)
        attrs[6][termios.VMIN] = 1
        attrs[6][termios.VTIME] = 0
        attrs[6][termios.VINTR] = b"\x03"
        termios.tcsetattr(self.fd, termios.TCSAFLUSH, attrs)
        return self

    def __exit__(self, *_error):
        try:
            self.discard()
            self.output.disable_bracketed_paste()
            self.output.flush()
        finally:
            termios.tcsetattr(self.fd, termios.TCSANOW, self.original)

    def input_ready(self, timeout):
        self.output.enable_bracketed_paste()
        self.output.flush()
        return bool(select.select([self.fd], [], [], timeout)[0])

    def discard(self):
        from prompt_toolkit.input.typeahead import clear_typeahead

        termios.tcflush(self.fd, termios.TCIFLUSH)
        if self.input is not None:
            clear_typeahead(self.input)

    def read(self, draft=""):
        from prompt_toolkit import PromptSession
        from prompt_toolkit.formatted_text import FormattedText
        from prompt_toolkit.input.vt100 import Vt100Input
        from prompt_toolkit.key_binding import KeyBindings
        from prompt_toolkit.keys import Keys

        class InterruptibleInput(Vt100Input):
            @contextmanager
            def raw_mode(inner):
                with super().raw_mode():
                    attrs = termios.tcgetattr(self.fd)
                    attrs[3] |= termios.ISIG
                    termios.tcsetattr(self.fd, termios.TCSANOW, attrs)
                    yield

        self.input = InterruptibleInput(sys.stdin)
        bindings = KeyBindings()

        @bindings.add("c-s", eager=True)
        def submit(event):
            if event.current_buffer.text.strip():
                event.app.exit(result=Submission(event.current_buffer.text))

        @bindings.add("c-x", eager=True)
        def command(event):
            text = event.current_buffer.text.strip()
            if text.startswith("/") and len(text.splitlines()) == 1:
                event.app.exit(result=Submission(text, command=True))
            else:
                event.app.output.bell()

        @bindings.add("c-c", eager=True)
        @bindings.add(Keys.SIGINT, eager=True)
        def cancel(event):
            event.app.exit(exception=KeyboardInterrupt())

        try:
            label = "wb-api> "
            if terminal_colors_enabled(sys.stdout):
                label = FormattedText([("ansicyan bold", label)])
            prompt = PromptSession(label, multiline=True, input=self.input, output=self.output,
                                   key_bindings=bindings, erase_when_done=True, enable_open_in_editor=False)
            result = prompt.prompt(default=draft)
            require(isinstance(result, Submission), "explicit_submit_required", "Use Ctrl+S or Ctrl+X to submit.")
            return result
        finally:
            # The editor and kernel can both retain typeahead already delivered
            # by a paste. Only fresh input may reach the next editor.
            self.discard()
