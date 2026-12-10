import { useEffect, useRef } from "react";

export function useCinematicPhoto() {
  const root = useRef<HTMLElement>(null);

  useEffect(() => {
    const container = root.current;
    const photo = container?.querySelector("[data-lava-photo]");
    if (!container || !photo) return;

    let active = true;
    let revert: (() => void) | undefined;

    async function mount() {
      const [{ gsap }, { ScrollTrigger }] = await Promise.all([
        import("gsap"),
        import("gsap/ScrollTrigger"),
      ]);
      if (!active || !container || !photo) return;
      gsap.registerPlugin(ScrollTrigger);

      const media = gsap.matchMedia(container);
      revert = () => media.revert();
      media.add(
        "(min-width: 900px) and (hover: hover) and (pointer: fine) and (prefers-reduced-motion: no-preference)",
        () => {
          gsap.fromTo(
            photo,
            { y: 0 },
            {
              y: 24,
              ease: "none",
              scrollTrigger: {
                trigger: container,
                start: "top top",
                end: "bottom top",
                scrub: 0.32,
              },
            },
          );
        },
      );
    }

    // The CSS composition stays visible if animation assets fail to load.
    void mount().catch(() => {
      revert?.();
    });
    return () => {
      active = false;
      revert?.();
    };
  }, []);

  return root;
}
