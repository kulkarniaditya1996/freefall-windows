"""
Main CLI entry point for Windows Freefall.
"""

import asyncio
import sys
import signal
from pathlib import Path
from typing import Optional

import click
from rich.console import Console
from rich.table import Table
from rich.panel import Panel
from rich.prompt import Prompt, Confirm

from freefall.config import (
    load_config, save_config, Config, set_api_key, get_api_key, delete_api_key,
    get_active_llm_config, CONFIG_DIR,
    STTConfig, TTSConfig, HotkeyConfig,
)
from freefall.llm.base import Message, MessageRole
from freefall.hotkey import PushToTalk
from freefall.stt import create_stt_provider
from freefall.tts import create_tts_provider
from freefall.llm import get_available_providers, create_provider
from freefall.modes import create_mode, ModeType, ModeContext
from freefall.screen.uia import get_uia
from freefall.screen.capture import get_capture
from freefall.safety import get_safety_gate
from freefall.memory import get_memory_store
from freefall.mcp import run_mcp_server
from freefall.utils.logger import setup_logging, get_logger

logger = get_logger(__name__)
console = Console()


class FreefallApp:
    """Main Freefall application."""

    def __init__(self, config: Config):
        self.config = config
        self.running = False
        self.push_to_talk: Optional[PushToTalk] = None
        self.stt = None
        self.tts = None
        self.llm = None
        self.mode = None
        self.safety_gate = None
        self.memory = None
        self.session_id = f"session_{int(asyncio.get_event_loop().time())}"

    async def initialize(self) -> bool:
        """Initialize all components."""
        try:
            # Setup logging
            setup_logging(self.config.log_level)

            # Initialize STT
            self.stt = create_stt_provider(self.config.stt)
            if not self.stt.is_available():
                console.print("[yellow]Warning: STT not available[/yellow]")

            # Initialize TTS
            self.tts = create_tts_provider(self.config.tts)
            if not self.tts.is_available():
                console.print("[yellow]Warning: TTS not available[/yellow]")

            # Initialize LLM
            providers = get_available_providers(self.config)
            if self.config.active_llm not in providers:
                console.print(f"[red]Error: Active LLM '{self.config.active_llm}' not available[/red]")
                console.print(f"Available: {list(providers.keys())}")
                return False

            self.llm = providers[self.config.active_llm]
            console.print(f"[green]Using LLM: {self.config.active_llm} ({self.llm.current_model})[/green]")

            # Initialize mode
            mode_type = ModeType(self.config.mode.default)
            self.mode = create_mode(
                mode_type,
                self.config.mode,
                self.config.screen,
                self.llm,
            )

            # Initialize safety gate
            self.safety_gate = get_safety_gate(self.config.safety)
            self.safety_gate.set_confirmation_callback(self._request_confirmation)

            # Initialize memory
            if self.config.memory.enabled:
                self.memory = get_memory_store(self.config.memory)

            # Initialize push-to-talk
            self.push_to_talk = PushToTalk(self.config.hotkey)
            self.push_to_talk.set_callback(self._on_hotkey_release)

            logger.info("Freefall initialized successfully")
            return True

        except Exception as e:
            logger.error(f"Initialization failed: {e}")
            console.print(f"[red]Initialization failed: {e}[/red]")
            return False

    def start(self) -> None:
        """Start the application."""
        # Store the main event loop for use in hotkey callback
        self._main_loop = asyncio.get_event_loop()

        if self.push_to_talk:
            self.push_to_talk.start()
        self.running = True
        console.print(f"[green]Freefall started! Hold {self.config.hotkey.key.upper()} to talk.[/green]")
        console.print("Press Ctrl+C to exit.")

    def stop(self) -> None:
        """Stop the application."""
        self.running = False
        if self.push_to_talk:
            self.push_to_talk.stop()
        console.print("[yellow]Freefall stopped[/yellow]")

    def _on_hotkey_release(self, duration: float) -> None:
        """Callback when hotkey is released."""
        if not self.running:
            return

        # Run the voice command handling in the main event loop
        asyncio.run_coroutine_threadsafe(
            self._handle_voice_command(),
            self._main_loop
        )

    async def _handle_voice_command(self) -> None:
        """Handle voice command: record -> transcribe -> process -> respond."""
        try:
            console.print("[cyan]Listening...[/cyan]")

            # Record audio (simplified - would use sounddevice in real implementation)
            # For now, simulate with text input
            user_input = await self._get_voice_input()

            if not user_input:
                return

            console.print(f"[dim]You said: {user_input}[/dim]")

            # Add to memory
            if self.memory:
                self.memory.add_conversation(self.session_id, "user", user_input)

            # Process with mode
            await self._process_request(user_input)

        except Exception as e:
            logger.error(f"Voice command handling failed: {e}")
            console.print(f"[red]Error: {e}[/red]")

    async def _get_voice_input(self) -> Optional[str]:
        """Get voice input (placeholder - would use sounddevice for real audio)."""
        # In a real implementation, this would:
        # 1. Record audio from microphone while hotkey held
        # 2. Send to STT for transcription
        # 3. Return transcribed text

        # For now, fall back to text input for testing
        return Prompt.ask("[cyan]Enter command (or 'quit' to exit)[/cyan]")

    async def _process_request(self, request: str) -> None:
        """Process user request through the current mode."""
        if request.lower() in ("quit", "exit", "stop"):
            self.stop()
            return

        # Get screen context
        uia = get_uia()
        elements, active_window = self.mode._get_screen_context(self.config.screen.target_app)

        # Get conversation history from memory
        history = []
        if self.memory:
            history = self.memory.get_conversation_history(self.session_id)

        # Create mode context
        context = ModeContext(
            user_request=request,
            screen_elements=elements,
            active_window=active_window,
            conversation_history=[
                Message(MessageRole(h['role']), h['content'])
                for h in history
            ],
            mode_config=self.config.mode,
        )

        # Execute mode
        console.print(f"[cyan]Processing in {self.mode.mode_type.value} mode...[/cyan]")
        result = await self.mode.execute(context)

        # Display result
        if result.success:
            console.print(Panel(result.final_response, title="Result", border_style="green"))
        else:
            console.print(Panel(result.error or "Unknown error", title="Error", border_style="red"))

        # Add to memory
        if self.memory:
            self.memory.add_conversation(self.session_id, "assistant", result.final_response)

        # Speak response if TTS available
        if self.tts and result.final_response:
            await self.tts.speak(result.final_response)

    async def _request_confirmation(self, message: str) -> bool:
        """Request user confirmation for risky action."""
        console.print(Panel(message, title="⚠️ Confirmation Required", border_style="yellow"))
        return Confirm.ask("Proceed?")


# CLI Commands
@click.group()
@click.option("--config", "-c", type=click.Path(exists=True), help="Config file path")
@click.option("--verbose", "-v", is_flag=True, help="Verbose logging")
@click.pass_context
def cli(ctx, config, verbose):
    """Windows Freefall - Voice + Screen AI Agent"""
    ctx.ensure_object(dict)
    ctx.obj["config_path"] = config
    ctx.obj["verbose"] = verbose

    # Load config
    config_obj = load_config(Path(config) if config else None)
    ctx.obj["config"] = config_obj

    if verbose:
        setup_logging("DEBUG")


@cli.command()
@click.pass_context
def run(ctx):
    """Run Freefall (hold Ctrl+Space to talk)."""
    config = ctx.obj["config"]

    async def main():
        app = FreefallApp(config)
        if await app.initialize():
            app.start()
            # Keep running
            try:
                while app.running:
                    await asyncio.sleep(1)
            except KeyboardInterrupt:
                pass
            finally:
                app.stop()
        else:
            sys.exit(1)

    asyncio.run(main())


@cli.command()
@click.argument("task")
@click.option("--mode", "-m", type=click.Choice(["drive", "dryrun", "background", "guide"]), default="drive")
@click.option("--llm", "-l", help="LLM provider to use")
@click.pass_context
def task(ctx, task, mode, llm):
    """Run a single task."""
    config = ctx.obj["config"]

    if llm:
        config.active_llm = llm

    async def main():
        # Initialize components
        providers = get_available_providers(config)
        if config.active_llm not in providers:
            console.print(f"[red]LLM '{config.active_llm}' not available[/red]")
            sys.exit(1)

        llm_provider = providers[config.active_llm]
        mode_type = ModeType[mode.upper()]
        mode_instance = create_mode(mode_type, config.mode, config.screen, llm_provider)

        # Get screen context
        uia = get_uia()
        elements, active_window = mode_instance._get_screen_context(config.screen.target_app)

        context = ModeContext(
            user_request=task,
            screen_elements=elements,
            active_window=active_window,
            mode_config=config.mode,
        )

        result = await mode_instance.execute(context)

        if result.success:
            console.print(Panel(result.final_response, title="Result", border_style="green"))
        else:
            console.print(Panel(result.error or "Failed", title="Error", border_style="red"))
            sys.exit(1)

    asyncio.run(main())


@cli.command()
@click.pass_context
def doctor(ctx):
    """Check system requirements and configuration."""
    config = ctx.obj["config"]

    console.print(Panel("Freefall Doctor", style="bold blue"))

    checks = []

    # Python version
    checks.append(("Python version", f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}", True))

    # Config file
    config_path = CONFIG_DIR / "config.yaml"
    checks.append(("Config file", str(config_path), config_path.exists()))

    # LLM providers
    providers = get_available_providers(config)
    for name, provider in providers.items():
        checks.append((f"LLM: {name}", provider.current_model, provider.is_available()))

    # STT
    from freefall.stt import WhisperLocalSTT
    stt = WhisperLocalSTT(config.stt)
    checks.append(("STT (Whisper)", config.stt.model, stt.is_available()))

    # TTS
    from freefall.tts import Pyttsx3TTS
    tts = Pyttsx3TTS(config.tts)
    checks.append(("TTS (pyttsx3)", "system", tts.is_available()))

    # UI Automation
    try:
        uia = get_uia()
        uia.initialize()
        checks.append(("UI Automation", "uiautomation", True))
    except Exception as e:
        checks.append(("UI Automation", str(e), False))

    # Screen capture
    try:
        capture = get_capture()
        capture.initialize()
        monitors = capture.get_monitors()
        checks.append(("Screen capture", f"{len(monitors)} monitor(s)", True))
    except Exception as e:
        checks.append(("Screen capture", str(e), False))

    # Memory
    if config.memory.enabled:
        memory = get_memory_store(config.memory)
        stats = memory.get_stats()
        checks.append(("Memory", f"{stats['total_entries']} entries", True))

    # Display results
    table = Table(title="Health Checks")
    table.add_column("Component")
    table.add_column("Details")
    table.add_column("Status")

    all_passed = True
    for name, details, passed in checks:
        status = "[green]OK PASS[/green]" if passed else "[red]FAIL[/red]"
        if not passed:
            all_passed = False
        table.add_row(name, details, status)

    console.print(table)

    if all_passed:
        console.print("\n[green]All checks passed![/green]")
    else:
        console.print("\n[red]Some checks failed. See above.[/red]")
        sys.exit(1)


@cli.command()
@click.pass_context
def demo(ctx):
    """Run a demo script."""
    config = ctx.obj["config"]

    demo_tasks = [
        "Open Notepad",
        "Type 'Hello from Freefall!'",
        "Save the file as demo.txt on Desktop",
    ]

    console.print(Panel("Running Demo", style="bold blue"))

    async def main():
        providers = get_available_providers(config)
        llm_provider = providers[config.active_llm]

        mode_instance = create_mode(ModeType.DRIVE, config.mode, config.screen, llm_provider)

        for i, task in enumerate(demo_tasks, 1):
            console.print(f"\n[cyan]Demo {i}/{len(demo_tasks)}: {task}[/cyan]")

            uia = get_uia()
            elements, active_window = mode_instance._get_screen_context(config.screen.target_app)

            context = ModeContext(
                user_request=task,
                screen_elements=elements,
                active_window=active_window,
                mode_config=config.mode,
            )

            result = await mode_instance.execute(context)

            if result.success:
                console.print(f"[green]OK {result.final_response}[/green]")
            else:
                console.print(f"[red]FAIL {result.error}[/red]")

            await asyncio.sleep(2)

    asyncio.run(main())


@cli.group()
def config_cmd():
    """Configuration management."""
    pass


@config_cmd.command("show")
@click.pass_context
def config_show(ctx):
    """Show current configuration."""
    config = ctx.obj["config"]

    # Hide API keys
    import yaml
    data = config.model_dump()
    if "llm" in data:
        for v in data["llm"].values():
            v.pop("api_key", None)

    console.print(yaml.dump(data, default_flow_style=False))


@config_cmd.command("set-key")
@click.argument("provider")
@click.argument("key")
@click.pass_context
def config_set_key(ctx, provider, key):
    """Set API key for a provider."""
    set_api_key(provider, key)
    console.print(f"[green]API key set for {provider}[/green]")


@config_cmd.command("get-key")
@click.argument("provider")
@click.pass_context
def config_get_key(ctx, provider):
    """Get API key for a provider."""
    key = get_api_key(provider)
    if key:
        console.print(f"[green]Key found for {provider} (hidden)[/green]")
    else:
        console.print(f"[yellow]No key set for {provider}[/yellow]")


@config_cmd.command("delete-key")
@click.argument("provider")
@click.pass_context
def config_delete_key(ctx, provider):
    """Delete API key for a provider."""
    delete_api_key(provider)
    console.print(f"[green]API key deleted for {provider}[/green]")


@config_cmd.command("set-llm")
@click.argument("provider")
@click.pass_context
def config_set_llm(ctx, provider):
    """Set active LLM provider."""
    config = ctx.obj["config"]
    if provider in config.llm:
        config.active_llm = provider
        save_config(config)
        console.print(f"[green]Active LLM set to {provider}[/green]")
    else:
        console.print(f"[red]Unknown provider: {provider}[/red]")
        sys.exit(1)


@cli.command()
@click.pass_context
def mcp(ctx):
    """Run MCP server for Claude Code integration."""
    config = ctx.obj["config"]

    if not config.mcp.enabled:
        console.print("[red]MCP server not enabled in config[/red]")
        sys.exit(1)

    # Print to stderr to avoid polluting stdout (used for JSON-RPC)
    import sys
    sys.stderr.write("\x1b[36mStarting MCP server...\x1b[0m\n")
    sys.stderr.flush()
    asyncio.run(run_mcp_server(config.mcp))


@cli.command()
@click.pass_context
def voices(ctx):
    """List available TTS voices."""
    config = ctx.obj["config"]

    from freefall.tts import create_tts_provider
    tts = create_tts_provider(config.tts)

    if not tts.is_available():
        console.print("[red]TTS not available[/red]")
        return

    voices = tts.get_voices()

    table = Table(title="Available TTS Voices")
    table.add_column("ID")
    table.add_column("Name")
    table.add_column("Languages")
    table.add_column("Gender")

    for v in voices:
        table.add_row(
            v.get("id", "")[:50],
            v.get("name", "")[:50],
            ", ".join(v.get("languages", []))[:50],
            v.get("gender", "unknown"),
        )

    console.print(table)


@cli.command()
@click.pass_context
def models(ctx):
    """List available LLM models."""
    config = ctx.obj["config"]

    providers = get_available_providers(config)

    for name, provider in providers.items():
        console.print(f"\n[bold]{name}[/bold] ({provider.current_model})")
        for model in provider.models:
            current = " (current)" if model == provider.current_model else ""
            console.print(f"  {model}{current}")


def main():
    """Main entry point."""
    cli(obj={})


if __name__ == "__main__":
    main()