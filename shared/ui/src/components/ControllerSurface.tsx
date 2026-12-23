import type { ReactNode } from 'react';
import { ControllerCard } from './ControllerCard';
import type { Controller, Device } from '../types';

export interface ControllerSurfaceProps {
  controller: Controller;
  target?: string;
  title?: string;
  /** Devices in display order; defaults to the controller's order. */
  devices?: Device[];
  dragHandle?: ReactNode;
  renderDevice: (device: Device, target: string, controller: Controller) => ReactNode;
  onOpen?: () => void;
  onRename?: () => void;
  /** Its devices hidden by the "hide simulated devices" switch (said in place of "no devices yet"). */
  hiddenCount?: number;
  onDelete?: () => void;
  onAddDevice?: () => void;
  onInstall?: () => void;
}

export function ControllerSurface({ controller, target = controller.id, title = controller.name, devices = controller.devices,
  dragHandle, renderDevice, onOpen, onRename, onDelete, onAddDevice, onInstall, hiddenCount }: ControllerSurfaceProps) {
  return (
    <ControllerCard title={title} controllerId={controller.id} online={controller.online} central={controller.central}
      dragHandle={dragHandle} onOpen={onOpen} onRename={onRename} onDelete={onDelete} onAddDevice={onAddDevice} onInstall={onInstall}
      simulated={!!(controller as { system?: { simulated?: boolean } }).system?.simulated} hiddenCount={hiddenCount}>
      {devices.map(device => renderDevice(device, target, controller))}
    </ControllerCard>
  );
}
