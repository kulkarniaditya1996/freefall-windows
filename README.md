# Windows Freefall

A Windows-native voice + screen AI agent inspired by [Freefall](https://github.com/walidboulanouar/freefall) (macOS).

**Talk, it clicks**: Hold `Ctrl+Space`, speak a request, and it executes actions through Windows UI Automation.

## Features

- **Voice Control**: Hold `Ctrl+Space` to speak commands (local Whisper STT)
- **Screen Automation**: Windows UI Automation for reliable element interaction
- **Multiple Modes**:
  - **Drive** - Real mouse/keyboard execution
  - **Dry-run** - Plan only, no execution
  - **Background** - Acts in target app, your pointer stays put
  - **Guide** - Explains & highlights, never acts
- **Multi-LLM Support**: Anthropic (Claude), OpenAI (GPT), Google (Gemini), Ollama (local), OpenRouter
- **Local STT**: Offline Whisper via faster-whisper (privacy-first)
- **TTS Feedback**: pyttsx3 for voice responses
- **MCP Server**: Integrate with Claude Code, Codex, Cursor
- **Safety Gate**: Confirms risky actions (delete, send, admin, etc.)
- **Persistent Memory**: Remembers conversations and patterns

## Installation

### Requirements

- Windows 10/11
- Python 3.10+
- Microphone for voice input

### Quick Install

```bash
git clone https://github.com/yourusername/freefall-win
cd freefall-win
pip install -e .
```

Or with uv:
```bash
uv pip install -e .
```

### GPU Acceleration (optional)

For faster Whisper transcription with CUDA:
```bash
pip install -e .[cuda]
```

## Configuration

Run the setup wizard:
```bash
freefall config set-key anthropic YOUR_API_KEY
freefall config set-key openai YOUR_API_KEY
freefall config set-key google YOUR_API_KEY
freefall config set-key openrouter YOUR_API_KEY
```

Set active LLM:
```bash
freefall config set-llm anthropic
```

Check system health:
```bash
freefall doctor
```

## Usage

### Run the agent
```bash
freefall run
```
Hold `Ctrl+Space`, speak your request, release to execute.

### Run a single task
```bash
freefall task "Open Notepad and type hello world"
freefall task "Click the start button" --mode dryrun
freefall task "Search for Python in Chrome" --llm openai
```

### Run demo
```bash
freefall demo
```

### Start MCP server (for Claude Code)
```bash
freefall mcp
```

Then in Claude Code:
```bash
claude mcp add freefall freefall mcp
```

### List voices
```bash
freefall voices
```

### List models
```bash
freefall models
```

## Configuration File

Config is stored at `%APPDATA%\freefall\config.yaml`. API keys are stored securely in Windows Credential Manager.

Example config:
```yaml
llm:
  anthropic:
    enabled: true
    model: claude-sonnet-4-5
  openai:
    enabled: true
    model: gpt-4o
  ollama:
    enabled: true
    model: llama3.1
    base_url: http://localhost:11434
active_llm: anthropic

stt:
  provider: whisper-local
  model: base
  device: auto

tts:
  provider: pyttsx3
  rate: 200

hotkey:
  key: ctrl+space
  hold_duration: 0.3

screen:
  backend: uiautomation
  target_app: null

safety:
  enabled: true
  risky_actions:
    - delete
    - send
    - submit
    - admin
  require_confirmation: true

mcp:
  enabled: true
  transport: stdio

mode:
  default: drive
```

## Architecture

```
freefall/
├── cli.py              # Main CLI entry point
├── config.py           # Configuration + Credential Manager
├── hotkey.py           # Global hotkey listener (Ctrl+Space)
├── stt/                # Speech-to-Text (Whisper local/API, Windows)
├── tts/                # Text-to-Speech (pyttsx3, Windows SAPI)
├── screen/
│   ├── uia.py          # Windows UI Automation wrapper
│   ├── capture.py      # Screen capture (mss)
│   └── actions.py      # Action execution (click, type, scroll)
├── llm/                # LLM providers (Anthropic, OpenAI, Google, Ollama, OpenRouter)
├── modes/              # Execution modes (Drive, Dry-run, Background, Guide)
├── safety/             # Safety gate for risky actions
├── memory/             # Persistent memory (SQLite)
├── mcp/                # MCP server for Claude Code
└── utils/              # Logging, keyring helpers
```

## How It Works

1. **Hotkey Press**: Hold `Ctrl+Space` to start listening
2. **Voice Recording**: Records audio while key held (min 0.3s)
3. **Transcription**: Local Whisper converts speech to text
4. **Screen Analysis**: UI Automation gets current screen elements
5. **LLM Planning**: LLM receives screen context + request, plans actions
6. **Safety Check**: Risky actions require confirmation
7. **Execution**: Actions executed via UI Automation or pyautogui
8. **Feedback**: TTS speaks result, memory updated

## Security

- API keys stored in Windows Credential Manager (encrypted)
- Local Whisper runs offline (no audio leaves your machine)
- Safety gate confirms destructive actions
- No telemetry or data collection

## Troubleshooting

### "UI Automation not working"
- Run as Administrator for full UIA access
- Some apps (e.g., Chrome) need `--force-renderer-accessibility` flag

### "Whisper model download failed"
- Check internet connection for first run
- Model cached at `%USERPROFILE%\.cache\huggingface\faster-whisper`

### "LLM not available"
- Run `freefall doctor` to check API keys
- Set keys with `freefall config set-key <provider> <key>`

### "Hotkey not working"
- Some apps capture global hotkeys
- Try changing hotkey in config: `freefall config set hotkey.key "alt+space"`

## Development

```bash
# Install dev dependencies
pip install -e .[dev]

# Run tests
pytest

# Lint
ruff check .
ruff format .
```

## License

MIT License - see LICENSE file for details.

## Credits

Inspired by [Freefall](https://github.com/walidboulanouar/freefall) by Walid Boulanouar.
Built with:
- [faster-whisper](https://github.com/guillaumekln/faster-whisper) for STT
- [uiautomation](https://github.com/yinkaisheng/UIAutomation) for Windows UI Automation
- [pyttsx3](https://github.com/nateshmbhat/pyttsx3) for TTS
- [MCP](https://github.com/modelcontextprotocol/python-sdk) for Claude Code integration
- [Rich](https://github.com/Textualize/rich) for terminal UI