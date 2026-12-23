/** The installed device packages, by what a device can do (capabilityKey in shared-ui), whatever its driver. */
import type { DeviceRegistry } from '@george-home/shared-ui';
import { switchDefinition } from '@george-home/mock-switch';
import { androidTvDefinition } from '@george-home/android-tv';
import { ledStripDefinition } from '@george-home/led-strip';
import { shellyDefinition } from '@george-home/shelly';
import { weatherStationDefinition } from '@george-home/weather-station';
import { mediaPlayerDefinition } from '@george-home/media-player';
import { lightsDefinition } from '@george-home/lights';
import { climateDefinition } from '@george-home/climate';
import { babySwingDefinition } from '@george-home/baby-swing';

export const registry: DeviceRegistry = {
  // By what a device can do (capabilityKey), whatever its driver.
  'capability:light': ledStripDefinition,
  'capability:switch': switchDefinition,
  'capability:switches': shellyDefinition,
  'capability:media': androidTvDefinition,
  'capability:sensors': weatherStationDefinition,
  'capability:player': mediaPlayerDefinition,
  'capability:lights': lightsDefinition,
  'capability:climate': climateDefinition,
  'capability:swing': babySwingDefinition,
};
