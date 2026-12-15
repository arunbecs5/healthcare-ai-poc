import { Pause, Play, RotateCcw, Square } from "lucide-react";
import { useEffect, useRef, useState } from "react";

export function AudioPlayer({
  src,
  autoPlay,
  onEnded,
}: {
  src: string | null;
  autoPlay: boolean;
  onEnded?: () => void;
}) {
  const audioRef = useRef<HTMLAudioElement>(null);
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const [playing, setPlaying] = useState(false);
  const [rate, setRate] = useState(1);
  const [volume, setVolume] = useState(1);
  const endedRef = useRef(onEnded);
  endedRef.current = onEnded;

  useEffect(() => {
    const audio = audioRef.current;
    const canvas = canvasRef.current;
    if (!audio || !canvas) return;
    const context = new AudioContext();
    const source = context.createMediaElementSource(audio);
    const analyser = context.createAnalyser();
    analyser.fftSize = 64;
    source.connect(analyser);
    analyser.connect(context.destination);
    const bars = new Uint8Array(analyser.frequencyBinCount);
    let frame = 0;
    const draw = () => {
      analyser.getByteFrequencyData(bars);
      const ctx = canvas.getContext("2d");
      if (ctx) {
        ctx.clearRect(0, 0, canvas.width, canvas.height);
        const width = canvas.width / bars.length;
        bars.forEach((value, index) => {
          const height = Math.max(4, (value / 255) * canvas.height);
          ctx.fillStyle = "#0f6f6a";
          ctx.fillRect(index * width + 1, canvas.height - height, width - 2, height);
        });
      }
      frame = requestAnimationFrame(draw);
    };
    frame = requestAnimationFrame(draw);
    return () => {
      cancelAnimationFrame(frame);
      void context.close();
    };
  }, []);

  useEffect(() => {
    const audio = audioRef.current;
    if (!audio) return;
    audio.playbackRate = rate;
    audio.volume = volume;
  }, [rate, volume]);

  useEffect(() => {
    const audio = audioRef.current;
    if (!audio || !src) return;
    audio.src = src;
    audio.load();
    if (!autoPlay) return;
    audio.play().then(() => setPlaying(true)).catch(() => setPlaying(false));
  }, [src, autoPlay]);

  if (!src) {
    return (
      <div className="rounded-2xl border border-line bg-white p-4">
        <p className="text-sm font-semibold text-ink">Text to speech</p>
        <p className="mt-1 text-sm text-slate-600">The spoken answer will play here after the model replies. Speech is a complete audio file, not a live stream.</p>
      </div>
    );
  }

  function toggle() {
    const audio = audioRef.current;
    if (!audio) return;
    if (audio.paused) {
      void audio.play();
      setPlaying(true);
    } else {
      audio.pause();
      setPlaying(false);
    }
  }

  function stop() {
    const audio = audioRef.current;
    if (!audio) return;
    audio.pause();
    audio.currentTime = 0;
    setPlaying(false);
  }

  function replay() {
    const audio = audioRef.current;
    if (!audio) return;
    audio.currentTime = 0;
    void audio.play();
    setPlaying(true);
  }

  return (
    <div className="rounded-2xl border border-line bg-white p-4">
      <canvas ref={canvasRef} width={480} height={64} className="h-16 w-full rounded-lg bg-mist" />
      <audio
        ref={audioRef}
        onPlay={() => setPlaying(true)}
        onPause={() => setPlaying(false)}
        onEnded={() => {
          setPlaying(false);
          endedRef.current?.();
        }}
      />
      <div className="mt-3 flex flex-wrap items-center gap-3">
        <button type="button" className="rounded-full bg-tide p-3 text-white" onClick={toggle} aria-label={playing ? "Pause" : "Play"}>
          {playing ? <Pause size={18} /> : <Play size={18} />}
        </button>
        <button type="button" className="rounded-full border border-line p-3" onClick={stop} aria-label="Stop">
          <Square size={18} />
        </button>
        <button type="button" className="rounded-full border border-line p-3" onClick={replay} aria-label="Replay">
          <RotateCcw size={18} />
        </button>
        <label className="text-xs text-slate-600">
          Speed
          <select className="ml-2 rounded-lg border border-line px-2 py-1" value={rate} onChange={(event) => setRate(Number(event.target.value))}>
            {[0.75, 1, 1.25, 1.5].map((item) => (
              <option key={item} value={item}>{item}×</option>
            ))}
          </select>
        </label>
        <label className="text-xs text-slate-600">
          Volume
          <input className="ml-2 align-middle" type="range" min={0} max={1} step={0.05} value={volume} onChange={(event) => setVolume(Number(event.target.value))} />
        </label>
      </div>
      <p className="mt-2 text-xs text-slate-500">Playback runs in the browser after a complete audio file is ready.</p>
    </div>
  );
}
