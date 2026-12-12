type Rect = { x: number; y: number; w: number; h: number };

export function fitTerritories<T extends Rect>(
  tiles: T[],
  width: number,
  height: number,
) {
  if (!tiles.length || width <= 0 || height <= 0) return [];
  let left = Infinity,
    top = Infinity,
    right = -Infinity,
    bottom = -Infinity;
  for (const t of tiles) {
    left = Math.min(left, t.x);
    top = Math.min(top, t.y);
    right = Math.max(right, t.x + t.w);
    bottom = Math.max(bottom, t.y + t.h);
  }
  if (right <= left || bottom <= top) return [];
  const sx = Math.max(1, width - 32) / (right - left);
  const sy = Math.max(1, height - 32) / (bottom - top);
  return tiles.map((t) => ({
    ...t,
    x: (t.x - (left + right) / 2) * sx,
    y: (t.y - (top + bottom) / 2) * sy,
    w: t.w * sx,
    h: t.h * sy,
  }));
}

export function clampPan(offset: number, viewport: number, extent: number) {
  // At magnification the viewport already crops the map. Limit additional overscroll.
  const limit =
    Math.abs(viewport - extent) / 2 + Math.min(viewport, extent) * 0.1;
  return Math.max(-limit, Math.min(limit, offset));
}

export function observeCanvasSize(
  element: HTMLElement,
  update: (size: [number, number]) => void,
) {
  let width = -1,
    height = -1;
  const measure = () => {
    if (width === element.clientWidth && height === element.clientHeight)
      return;
    width = element.clientWidth;
    height = element.clientHeight;
    update([width, height]);
  };
  const observer = new ResizeObserver(measure);
  measure();
  observer.observe(element);
  return () => observer.disconnect();
}

export function fitScale(
  width: number,
  height: number,
  rect: { w: number; h: number },
) {
  return Math.min(
    width / (rect.w + 64),
    height / (rect.h + 64),
    (0.85 * width) / rect.w,
    (0.85 * height) / rect.h,
  );
}
