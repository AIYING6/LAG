/** DOM canvas slots for recognition PiP views (read from R3F useFrame). */

export type RecognitionPipSlot = {
  windowId: string;
  canvas: HTMLCanvasElement;
};

const slots = new Map<string, RecognitionPipSlot>();

export const recognitionPipRegistry = {
  register(windowId: string, canvas: HTMLCanvasElement) {
    slots.set(windowId, { windowId, canvas });
  },

  unregister(windowId: string, canvas?: HTMLCanvasElement | null) {
    const existing = slots.get(windowId);
    if (!existing) return;
    if (canvas && existing.canvas !== canvas) return;
    slots.delete(windowId);
  },

  get(windowId: string): RecognitionPipSlot | undefined {
    return slots.get(windowId);
  },

  list(): RecognitionPipSlot[] {
    return Array.from(slots.values());
  },
};
