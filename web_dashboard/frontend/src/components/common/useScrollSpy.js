"use client";

import { useCallback, useEffect, useRef, useState } from "react";

/** Theo dõi section nào đang ở đầu viewport để tô sáng đúng mục trong sidebar
 *  mục lục (LineSidebar) — dùng chung cho mọi trang report-cuộn-dài (Dashboard,
 *  Mapping, Arm IK). suppressUntilRef tránh việc click-scroll-tới rồi bị scroll
 *  handler ghi đè lại activeIndex trước khi scrollIntoView xong. */
export default function useScrollSpy(sectionIds) {
  const [activeIndex, setActiveIndex] = useState(0);
  const suppressUntilRef = useRef(0);

  useEffect(() => {
    const pick = () => {
      if (performance.now() < suppressUntilRef.current) return;
      const probe = window.innerHeight * 0.3;
      let current = 0;
      for (let i = 0; i < sectionIds.length; i++) {
        const el = document.getElementById(sectionIds[i]);
        if (el && el.getBoundingClientRect().top <= probe) current = i;
      }
      setActiveIndex(current);
    };

    pick();
    window.addEventListener("scroll", pick, { passive: true });
    window.addEventListener("resize", pick);
    return () => {
      window.removeEventListener("scroll", pick);
      window.removeEventListener("resize", pick);
    };
  }, [sectionIds]);

  const setActive = useCallback((index, suppressMs = 800) => {
    suppressUntilRef.current = performance.now() + suppressMs;
    setActiveIndex(index);
  }, []);

  return [activeIndex, setActive];
}
