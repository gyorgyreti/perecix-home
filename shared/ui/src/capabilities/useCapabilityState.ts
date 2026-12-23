/**
 * A device whose commands are applied in the browser by the catalogue's meaning (no backend): for Storybook and
 * previews. A value the catalogue would refuse is ignored, like the central would refuse it.
 */
import { useCallback, useState } from 'react';
import type { CapabilityAddress } from './DeviceCapabilityView';
import { acceptValue, property, type DeviceV1, type PropertyValue } from './model';

export function applySet(device: DeviceV1, address: CapabilityAddress, values: Record<string, PropertyValue>): DeviceV1 {
  return {
    ...device,
    channels: device.channels.map(channel => channel.index !== address.channel ? channel : {
      ...channel,
      capabilities: channel.capabilities.map(item => {
        if (item.type !== address.capability || (item.instance ?? 1) !== (address.instance ?? 1)) return item;
        const state = { ...item.state };
        for (const [name, value] of Object.entries(values)) {
          const spec = property(item, name);
          const accepted = spec && spec.access.includes('write') ? acceptValue(spec, value) : undefined;
          if (accepted !== undefined) state[name] = accepted;
        }
        if ('color' in values && 'effect' in state) state.effect = null;  // a steady colour ends an animation
        return { ...item, state };
      }),
    }),
  };
}

export function useCapabilityState(initial: DeviceV1) {
  const [device, setDevice] = useState(initial);
  const [log, setLog] = useState<string[]>([]);
  const note = (line: string) => setLog(lines => [line, ...lines].slice(0, 8));
  const onSet = useCallback((address: CapabilityAddress, values: Record<string, PropertyValue>) => {
    setDevice(current => applySet(current, address, values));
    note(`set ${address.capability} ${JSON.stringify(values)}`);
  }, []);
  const onLive = useCallback((address: CapabilityAddress, values: Record<string, PropertyValue>) => {
    setDevice(current => applySet(current, address, values));
    note(`live ${address.capability} ${JSON.stringify(values)}`);
  }, []);
  const onAction = useCallback((address: CapabilityAddress, action: string, args: Record<string, PropertyValue>) => {
    note(`action ${address.capability}.${action} ${JSON.stringify(args)}`);
  }, []);
  return { device, setDevice, log, onSet, onLive, onAction };
}
