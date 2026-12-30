"""CLI subcommands for Layer 6: Tiered CPU-first VAD, STT, TTS, and live voice chat."""

from __future__ import annotations

import json
import tempfile
from pathlib import Path
from typing import Any

import httpx
import typer
from nadia_profiler import compute_memory_budget, probe_hardware
from nadia_voice import (
    LocalVoiceOrchestrator,
    SherpaOnnxTts,
    SileroVadGatekeeper,
    StreamingAudioPlayer,
    SubprocessSttWorker,
    VoiceSidecarManager,
    WarmSttWorker,
    infer_stt_engine,
    list_voice_presets,
    play_wav,
    record_push_to_talk,
    resolve_voice_target,
    select_voice_profile,
)
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from nadia.tools.assistant_prompt import build_nadia_system_prompt

voice_app = typer.Typer(
    help="Layer 6: On-demand CPU-first VAD, STT, and streaming TTS voice I/O.",
    no_args_is_help=True,
)
console = Console()


def _resolve_voice_selection(
    mgr: VoiceSidecarManager,
    stt_choice: str,
    tts_choice: str,
    ram_tier: str,
) -> tuple[Path | None, Path | None, dict[str, Any]]:
    prof = select_voice_profile(ram_tier)
    if stt_choice.strip().lower() == "auto":
        stt_dir = mgr.resolve_stt_dir(prof["stt_id"]) or mgr.resolve_stt_dir("auto")
    else:
        stt_dir = mgr.resolve_stt_dir(stt_choice)
    if tts_choice.strip().lower() == "auto":
        tts_dir = mgr.resolve_tts_dir(prof["tts_id"]) or mgr.resolve_tts_dir("auto")
    else:
        tts_dir = mgr.resolve_tts_dir(tts_choice)
    return stt_dir, tts_dir, prof


@voice_app.command("voices")
def voice_list() -> None:
    """List lightweight Female & Male voice presets (0 extra RAM for Kokoro built-ins)."""
    mgr = VoiceSidecarManager()
    ram_tier = probe_hardware().ram_tier.value
    presets = list_voice_presets(mgr, ram_tier=ram_tier)
    table = Table(title=f"Available Voices (host tier: {ram_tier})", border_style="cyan")
    table.add_column("ID", style="bold cyan")
    table.add_column("Name")
    table.add_column("Gender")
    table.add_column("Accent")
    table.add_column("Engine")
    table.add_column("Tier")
    table.add_column("Status")
    for p in presets:
        status = (
            "[green]installed[/green]"
            if p["installed"]
            else f"[dim]~{p['disk_mb']} MB download[/dim]"
        )
        table.add_row(
            str(p["id"]),
            str(p["name"]),
            str(p["gender"]),
            str(p["accent"]),
            str(p["engine"]),
            str(p["min_tier"]),
            status,
        )
    console.print(table)
    console.print(
        "[dim]Switch anytime with: nadia voice speak 'Hi' --voice <id> "
        "or install lightweight Piper voice: nadia voice setup --voice <id>[/dim]"
    )


@voice_app.command("setup")
def voice_setup(
    tier: str | None = typer.Option(
        None,
        "--tier",
        help="Install recommended stack for RAM tier: 4gb|8gb|12-16gb|16gb+ (auto if omitted).",
    ),
    stt: str | None = typer.Option(
        None,
        "--stt",
        help="Explicit STT sidecar (moonshine-tiny, whisper-base, whisper-distil-small, ...).",
    ),
    tts: str | None = typer.Option(
        None,
        "--tts",
        help="Explicit TTS sidecar (piper-lessac, piper-ryan-low, kokoro-onnx, ...).",
    ),
    gender: str = typer.Option(
        "female",
        "--gender",
        help="Default voice gender: female|male.",
    ),
    voice: str | None = typer.Option(
        None,
        "--voice",
        help="Optional specific Piper voice sidecar ID to install (e.g., piper-ryan-low).",
    ),
) -> None:
    """Download compact ONNX voice sidecars matched to host RAM tier into ~/.nadia/sidecars."""
    mgr = VoiceSidecarManager()
    resolved_tier = tier or probe_hardware().ram_tier.value
    prof = select_voice_profile(resolved_tier, gender=gender)
    target_stt = stt or prof["stt_id"]
    target_tts = voice or tts or prof["tts_id"]
    console.print(
        f"[cyan]Setting up voice stack for tier={resolved_tier} gender={gender} "
        f"(VAD=silero-vad, STT={target_stt}, TTS={target_tts})...[/cyan]"
    )
    paths = mgr.ensure_default_stack(stt=target_stt, tts=target_tts)
    for role, path in paths.items():
        console.print(f"  [green]{role}[/green]: {path}")


@voice_app.command("transcribe")
def voice_transcribe(
    wav_path: str,
    engine: str = typer.Option("auto", "--engine"),
) -> None:
    """Run Silero VAD + transient STT subprocess on a WAV file."""
    mgr = VoiceSidecarManager()
    stt_dir = mgr.resolve_stt_dir(engine)
    if stt_dir is None:
        console.print("[red]STT sidecar missing. Run 'nadia voice setup'.[/red]")
        raise typer.Exit(code=1)
    vad = SileroVadGatekeeper(model_path=mgr.resolve_vad_path())
    vad_info = vad.detect_speech_wav(Path(wav_path))
    if not vad_info["has_speech"]:
        console.print("[yellow]No speech detected (VAD gated).[/yellow]")
        return
    resolved_engine = infer_stt_engine(stt_dir)
    worker = SubprocessSttWorker(model_dir=stt_dir, engine=resolved_engine)
    text, metrics = worker.transcribe_with_metrics(Path(wav_path))
    console.print(Panel(text, title=f"Transcript [{stt_dir.name}]", border_style="cyan"))
    console.print(
        f"[dim]RTF: {metrics['stt_rtf']} | Transient RAM: {metrics['transient_ram_mb']} MB | "
        f"Leaked: {metrics['leaked_ram_mb']} MB[/dim]"
    )


@voice_app.command("speak")
def voice_speak(
    text: str,
    tts_id: str = typer.Option("auto", "--tts"),
    voice: str = typer.Option("auto", "--voice", help="Voice preset ID (e.g., am_michael)."),
    gender: str = typer.Option("female", "--gender", help="Default voice gender: female|male."),
    speed: float = typer.Option(1.0, "--speed", help="Speaking rate (0.75-1.35)."),
    out: str = typer.Option("nadia_speech.wav", "--out"),
    play: bool = typer.Option(False, "--play"),
) -> None:
    """Synthesize speech locally using Piper VITS or Kokoro-82M ONNX."""
    mgr = VoiceSidecarManager()
    ram_tier = probe_hardware().ram_tier.value
    target = resolve_voice_target(
        mgr, ram_tier, voice_id=voice, gender=gender, tts_choice=tts_id
    )
    tts_dir = target["tts_dir"]
    if tts_dir is None:
        console.print(
            f"[red]TTS voice '{target['tts_sidecar']}' missing.[/red] "
            f"Run: nadia voice setup --voice {target['tts_sidecar']}"
        )
        raise typer.Exit(code=1)
    tts = SherpaOnnxTts(
        model_dir=tts_dir,
        voice=str(target["voice"]),
        speaker_id=int(target["speaker_id"]),
        speed=max(0.75, min(1.35, speed)),
    )
    path, synth_ms, audio_s, rtf = tts.synthesize_with_metrics(text, Path(out))
    console.print(
        f"[green]Saved[/green] {path} [{tts.engine}:{target['voice']}] "
        f"({audio_s:.2f}s audio, {synth_ms:.0f} ms, RTF={rtf})"
    )
    if play:
        play_wav(path)


@voice_app.command("turn")
def voice_turn(
    wav_path: str,
    url: str = typer.Option("http://127.0.0.1:8080", "--url"),
    out: str = typer.Option("nadia_reply.wav", "--out"),
    engine: str = typer.Option("auto", "--engine"),
    tts_id: str = typer.Option("auto", "--tts"),
    voice: str = typer.Option("auto", "--voice", help="Voice preset ID (e.g., am_michael)."),
    gender: str = typer.Option("female", "--gender", help="Default voice gender: female|male."),
    play: bool = typer.Option(False, "--play"),
) -> None:
    """Run one full Voice-to-Voice turn: VAD -> transient STT -> LLM stream -> streaming TTS."""
    mgr = VoiceSidecarManager()
    profile = probe_hardware()
    budget = compute_memory_budget(profile)
    stt_dir, _, _ = _resolve_voice_selection(mgr, engine, tts_id, profile.ram_tier.value)
    target = resolve_voice_target(
        mgr, profile.ram_tier.value, voice_id=voice, gender=gender, tts_choice=tts_id
    )
    tts_dir = target["tts_dir"]
    if stt_dir is None or tts_dir is None:
        console.print("[red]Voice sidecars missing. Run 'nadia voice setup'.[/red]")
        raise typer.Exit(code=1)
    orch = LocalVoiceOrchestrator(
        vad=SileroVadGatekeeper(model_path=mgr.resolve_vad_path()),
        stt=SubprocessSttWorker(model_dir=stt_dir, engine=infer_stt_engine(stt_dir)),
        tts=SherpaOnnxTts(
            model_dir=tts_dir,
            voice=str(target["voice"]),
            speaker_id=int(target["speaker_id"]),
        ),
        llm_base_url=url,
        budget_gb=budget.total_model_budget_gb,
    )
    res = orch.run_turn_detailed(Path(wav_path), Path(out))
    if not res["speech_detected"]:
        console.print("[yellow]No speech detected (VAD gated).[/yellow]")
        return
    m = res["metrics"]
    console.print(Panel(f"You: {res['transcript']}\nAI: {res['reply']}", title="Voice Turn"))
    console.print(
        f"[dim]First audio: {m['first_audio_ms']} ms | STT RTF: {m['stt_rtf']} | "
        f"TTS RTF: {m['tts_rtf']} | Peak RAM: {m['peak_total_ram_gb']} GiB[/dim]"
    )
    if play and res["output_wav"]:
        play_wav(Path(res["output_wav"]))


@voice_app.command("chat")
def voice_chat(
    url: str = typer.Option("http://127.0.0.1:8080", "--url"),
    model: str = typer.Option("qwen3.5-2b-mtp-q4", "--model"),
    stt: str = typer.Option("auto", "--stt", help="STT sidecar or 'auto' for RAM-tier best."),
    tts: str = typer.Option("auto", "--tts", help="TTS sidecar or 'auto' for RAM-tier best."),
    voice: str = typer.Option("auto", "--voice", help="Voice preset ID (e.g., am_michael)."),
    gender: str = typer.Option("female", "--gender", help="Default voice gender: female|male."),
    max_seconds: float = typer.Option(15.0, "--max-seconds"),
    auto_stop: bool = typer.Option(False, "--auto-stop", help="Auto-stop on silence tail."),
    no_play: bool = typer.Option(False, "--no-play"),
    web_search: bool | None = typer.Option(
        None,
        "--web-search/--no-web-search",
        help="Force web search on/off (omit to use server smart auto mode).",
    ),
) -> None:
    """Interactive push-to-talk voice chat in the terminal (Mic -> STT -> LLM -> TTS)."""
    mgr = VoiceSidecarManager()
    profile = probe_hardware()
    stt_dir, _, prof = _resolve_voice_selection(mgr, stt, tts, profile.ram_tier.value)
    target = resolve_voice_target(
        mgr, profile.ram_tier.value, voice_id=voice, gender=gender, tts_choice=tts
    )
    tts_dir = target["tts_dir"]
    if stt_dir is None or tts_dir is None:
        console.print("[red]Voice sidecars missing. Run 'nadia voice setup'.[/red]")
        raise typer.Exit(code=1)

    try:
        r = httpx.get(f"{url.rstrip('/')}/health", timeout=5.0)
        if r.status_code >= 500:
            raise RuntimeError(f"HTTP {r.status_code}")
    except Exception as exc:
        console.print(
            f"[red]Cannot reach N.A.D.I.A. server at {url} ({exc}).[/red]\n"
            f"[dim]Start it first with: nadia serve {model} --port 8080[/dim]"
        )
        raise typer.Exit(code=1) from exc

    vad = SileroVadGatekeeper(model_path=mgr.resolve_vad_path())
    stt_engine = infer_stt_engine(stt_dir)
    stt_worker: Any = (
        WarmSttWorker(model_dir=stt_dir, engine=stt_engine)
        if prof["keep_stt_warm"]
        else SubprocessSttWorker(model_dir=stt_dir, engine=stt_engine)
    )
    tts_engine = SherpaOnnxTts(
        model_dir=tts_dir,
        num_threads=2,
        voice=str(target["voice"]),
        speaker_id=int(target["speaker_id"]),
    )
    messages: list[dict[str, str]] = [
        {
            "role": "system",
            "content": build_nadia_system_prompt(
                voice_mode=True,
                web_search_enabled=(web_search is not False),
                tools_enabled=True,
                model_id=model,
            ),
        }
    ]
    ws_label = "auto" if web_search is None else ("on" if web_search else "off")
    stt_mode = "warm" if prof["keep_stt_warm"] else "transient"

    console.print(
        Panel(
            f"[bold]Model:[/bold] {model} ({url}) | [bold]Web Search:[/bold] {ws_label}\n"
            f"[bold]STT:[/bold] {stt_dir.name} ({stt_mode}) | "
            f"[bold]TTS:[/bold] {tts_dir.name} ({tts_engine.engine})\n"
            "[bold]Controls:[/bold] Press [cyan]Enter[/cyan] to start talking "
            "(press Enter again to stop), type a message to chat, or [cyan]q[/cyan] to quit.",
            title="N.A.D.I.A. Live Voice Chat",
            border_style="green",
        )
    )

    with tempfile.TemporaryDirectory(prefix="nadia_vchat_") as tmp:
        tmp_dir = Path(tmp)
        turn = 0
        while True:
            try:
                user_line = input("\n[Enter=talk | type text | q=quit]> ").strip()
            except (EOFError, KeyboardInterrupt):
                break
            if user_line.lower() in {"q", "quit", "exit"}:
                break

            stt_rtf_txt = "-"
            if user_line == "":
                wav_in = tmp_dir / f"in_{turn}.wav"
                console.print(
                    f"[bold cyan]Listening...[/bold cyan] "
                    f"(speak now, press Enter to stop, max {int(max_seconds)}s)"
                )
                record_push_to_talk(
                    wav_in, sample_rate=16000, max_seconds=max_seconds, auto_stop=auto_stop
                )
                vad_info = vad.detect_speech_wav(wav_in)
                if not vad_info["has_speech"]:
                    console.print("[yellow]No speech detected (VAD gated). Try again.[/yellow]")
                    continue
                user_text, stt_metrics = stt_worker.transcribe_with_metrics(wav_in)
                stt_rtf_txt = f"{stt_metrics['stt_rtf']:.2f}"
                if not user_text.strip():
                    console.print("[yellow]Empty transcript. Try again.[/yellow]")
                    continue
                console.print(f"[bold]You:[/bold] {user_text}")
            else:
                user_text = user_line

            messages.append({"role": "user", "content": user_text})
            # Keep system prompt + sliding window of last 6 messages for crisp small-model focus.
            window_messages = [messages[0], *messages[1:][-6:]]

            def _token_stream(msgs: list[dict[str, str]] = window_messages) -> Any:
                payload: dict[str, Any] = {
                    "model": model,
                    "messages": msgs,
                    "max_tokens": 192,
                    "temperature": 0.2,
                    "stream": True,
                    "voice_mode": True,
                    "assistant_tools": True,
                }
                if web_search is not None:
                    payload["web_search"] = web_search
                with httpx.stream(
                    "POST",
                    f"{url.rstrip('/')}/v1/chat/completions",
                    json=payload,
                    timeout=120.0,
                ) as resp:
                    resp.raise_for_status()
                    for line in resp.iter_lines():
                        if not line.startswith("data: "):
                            continue
                        raw = line[6:].strip()
                        if raw == "[DONE]":
                            break
                        obj = json.loads(raw)
                        delta = (obj.get("choices") or [{}])[0].get("delta", {}).get("content")
                        if delta:
                            yield str(delta)

            wav_out = tmp_dir / f"out_{turn}.wav"
            player = StreamingAudioPlayer() if not no_play else None
            reply_text, _, tts_m = tts_engine.synthesize_stream(
                _token_stream(),
                output_path=wav_out,
                on_chunk=player.enqueue if player is not None else None,
            )
            messages.append({"role": "assistant", "content": reply_text})
            console.print(f"[bold green]N.A.D.I.A.:[/bold green] {reply_text}")
            console.print(
                f"[dim]STT RTF: {stt_rtf_txt} | TTS RTF: {tts_m['tts_rtf']:.2f} | "
                f"LLM->Audio: {tts_m['first_audio_ms']:.0f} ms[/dim]"
            )
            if player is not None:
                player.finish(wait=True)
            turn += 1

    console.print("[dim]Voice chat ended.[/dim]")
