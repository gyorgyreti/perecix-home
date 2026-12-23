import { useEffect, useRef, useState } from 'react';
import type { DeviceCommand } from '../types';
import type { DeviceViewProps, LiveValue } from './definition';

/** At most one live value per this many ms while dragging. */
export const LIVE_INTERVAL_MS = 80;
/** After a click (a colour, an animation), the confirmed command follows once nothing new came for this long. */
export const CONFIRM_AFTER_MS = 2000;

/**
 * How every continuous or quickly repeated control sends (brightness, colour, animation, speed):
 * the device follows at once, nothing waits for an answer, and only the last value is confirmed.
 *
 * - `drag(live)` while a slider or wheel moves: sent at once (a few times a second), no answer awaited;
 * - `commit(command)` when it is let go: the ordinary, confirmed command;
 * - `tap(live, command)` for a click: sent live at once, confirmed after CONFIRM_AFTER_MS without a new click.
 *
 * Without a live channel (`view.sendLive` absent) everything goes as ordinary commands.
 */
export function useLiveControl(view: Pick<DeviceViewProps, 'send' | 'sendLive'>) {
  const lastLive = useRef(0);
  const timer = useRef<ReturnType<typeof setTimeout>>();
  const waiting = useRef<DeviceCommand>();
  const sender = useRef(view);
  sender.current = view;

  // Leaving the page or the widget: a confirmation still waiting goes at once.
  useEffect(() => () => {
    clearTimeout(timer.current);
    if (waiting.current) sender.current.send(waiting.current);
  }, []);

  function flushLater(command: DeviceCommand) {
    clearTimeout(timer.current);
    waiting.current = command;
    timer.current = setTimeout(() => {
      waiting.current = undefined;
      sender.current.send(command);
    }, CONFIRM_AFTER_MS);
  }

  return {
    drag(live: LiveValue) {
      if (!view.sendLive || Date.now() - lastLive.current < LIVE_INTERVAL_MS) return;
      lastLive.current = Date.now();
      view.sendLive(live);
    },
    commit(command: DeviceCommand) {
      clearTimeout(timer.current);
      waiting.current = undefined;
      view.send(command);
    },
    tap(live: LiveValue, command: DeviceCommand) {
      if (!view.sendLive) {
        view.send(command);
        return;
      }
      view.sendLive(live);
      flushLater(command);
    },
  };
}

/**
 * A value just set shows at once and stays until the device confirms it (or `holdMs` passes, e.g. it failed):
 * the confirmed state lags behind live control, and snapping back to it in between looks like a jump.
 * Returns [the value to show, hold(value)].
 */
export function useHeld<T>(confirmed: T, holdMs = 5000): [T, (value: T) => void] {
  const [held, setHeld] = useState<{ value: T } | null>(null);
  useEffect(() => {
    if (held && held.value === confirmed) setHeld(null);
  }, [confirmed, held]);
  useEffect(() => {
    if (!held) return;
    const timer = setTimeout(() => setHeld(null), holdMs);
    return () => clearTimeout(timer);
  }, [held, holdMs]);
  return [held ? held.value : confirmed, value => setHeld({ value })];
}
