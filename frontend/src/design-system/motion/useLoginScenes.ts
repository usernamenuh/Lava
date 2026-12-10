import { useEffect, useRef, useState } from "react";
import type { gsap } from "gsap";
import { drawDisasterScene } from "./drawDisasterScene";
import { drawEarthquakeScene } from "./drawEarthquakeScene";

export function useLoginScenes() {
  const disasterCanvas = useRef<HTMLCanvasElement>(null);
  const earthquakeCanvas = useRef<HTMLCanvasElement>(null);
  const changePlayback = useRef<(paused: boolean) => void>(null);
  const [paused, setPaused] = useState(false);
  const [animationUnavailable, setAnimationUnavailable] = useState(false);

  useEffect(() => {
    const disaster = disasterCanvas.current;
    const earthquake = earthquakeCanvas.current;
    const landscapeContext = disaster?.getContext("2d", { alpha: false });
    const earthquakeContext = earthquake?.getContext("2d");
    if (!disaster || !earthquake || !landscapeContext || !earthquakeContext) {
      return;
    }

    const scenes = [
      { canvas: disaster, context: landscapeContext, draw: drawDisasterScene },
      {
        canvas: earthquake,
        context: earthquakeContext,
        draw: drawEarthquakeScene,
      },
    ];
    const visible = new Set<Element>();
    const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)");
    const clock = { progress: 0 };
    let animation: gsap.core.Tween | undefined;
    let loading = false;
    let mounted = true;
    let userPaused = false;

    function sync() {
      const playing =
        visible.size > 0 &&
        !document.hidden &&
        !userPaused &&
        !reducedMotion.matches;
      animation?.paused(!playing);
      if (!playing || animation || loading) return;

      loading = true;
      void import("gsap")
        .then(({ gsap }) => {
          if (!mounted) return;
          animation = gsap.to(clock, {
            progress: 1,
            repeat: -1,
            duration: 11,
            ease: "none",
            paused: true,
            onUpdate() {
              for (const { canvas, context, draw } of scenes) {
                if (visible.has(canvas)) {
                  draw(context, canvas.width, canvas.height, clock.progress);
                }
              }
            },
          });
          sync();
        })
        .catch(() => {
          if (mounted) setAnimationUnavailable(true);
        });
    }

    const resize = new ResizeObserver((entries) => {
      for (const entry of entries) {
        const scene = scenes.find(({ canvas }) => canvas === entry.target);
        if (!scene) continue;
        const { width, height } = entry.contentRect;
        const pixelRatio = Math.min(window.devicePixelRatio, 1.5);
        scene.canvas.width = Math.max(1, Math.round(width * pixelRatio));
        scene.canvas.height = Math.max(1, Math.round(height * pixelRatio));
        scene.draw(
          scene.context,
          scene.canvas.width,
          scene.canvas.height,
          clock.progress,
        );
      }
    });

    const intersection = new IntersectionObserver((entries) => {
      for (const { target, isIntersecting } of entries) {
        if (isIntersecting) visible.add(target);
        else visible.delete(target);
      }
      sync();
    });

    changePlayback.current = (value) => {
      userPaused = value;
      sync();
    };
    for (const { canvas } of scenes) {
      resize.observe(canvas);
      intersection.observe(canvas);
    }
    reducedMotion.addEventListener("change", sync);
    document.addEventListener("visibilitychange", sync);

    return () => {
      mounted = false;
      changePlayback.current = null;
      resize.disconnect();
      intersection.disconnect();
      reducedMotion.removeEventListener("change", sync);
      document.removeEventListener("visibilitychange", sync);
      animation?.kill();
    };
  }, []);

  useEffect(() => {
    changePlayback.current?.(paused);
  }, [paused]);

  return {
    disasterCanvas,
    earthquakeCanvas,
    paused,
    animationUnavailable,
    togglePlayback: () => setPaused((value) => !value),
  };
}
