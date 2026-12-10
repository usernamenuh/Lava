import { useEffect, useLayoutEffect, useRef } from "react";
import type Lenis from "lenis";

const smoothScrollQuery =
  "(min-width: 900px) and (hover: hover) and (pointer: fine) and (prefers-reduced-motion: no-preference)";

export function useWorkspaceScroll(pathname: string) {
  const instance = useRef<Lenis | undefined>(undefined);

  useEffect(() => {
    const preferences = window.matchMedia(smoothScrollQuery);
    let active = true;

    async function syncScroll() {
      if (!preferences.matches) {
        instance.current?.destroy();
        instance.current = undefined;
        return;
      }

      const lenis = await import("lenis").catch(() => undefined);
      if (lenis && active && preferences.matches && !instance.current) {
        instance.current = new lenis.default({ autoRaf: true, lerp: 0.16 });
      }
    }

    void syncScroll();
    preferences.addEventListener("change", syncScroll);
    return () => {
      active = false;
      preferences.removeEventListener("change", syncScroll);
      instance.current?.destroy();
      instance.current = undefined;
    };
  }, []);

  useLayoutEffect(() => {
    if (instance.current) {
      instance.current.scrollTo(0, { immediate: true, force: true });
    } else {
      window.scrollTo(0, 0);
    }
  }, [pathname]);
}
