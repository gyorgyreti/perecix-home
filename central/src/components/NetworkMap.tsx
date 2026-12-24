import cytoscape, { type Core, type ElementDefinition, type StylesheetStyle } from 'cytoscape';
import { Box, ButtonBase, CircularProgress, IconButton, Stack, Tooltip, Typography } from '@mui/material';
import { useColorScheme, useTheme } from '@mui/material/styles';
import Add from '@mui/icons-material/Add';
import CloudOffOutlined from '@mui/icons-material/CloudOffOutlined';
import FitScreenOutlined from '@mui/icons-material/FitScreenOutlined';
import HubOutlined from '@mui/icons-material/HubOutlined';
import Remove from '@mui/icons-material/Remove';
import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import {
  DeviceIcon, kindLabelOf, platformMessages, useLocalized, useMessages,
  type AnyDeviceDefinition, type Controller, type Device,
  MachineIcon,
} from '@george-home/shared-ui';
import { floorPlanUrl, seedOf } from '../map/floorPlan';
import { appMessages } from '../messages';

export interface MapGroup {
  target: string;
  name: string;
  controller: Controller;
  /** Devices in display order. */
  devices: Device[];
}

export interface NetworkMapProps {
  groups: MapGroup[];
  definitionOf: (device: Device) => AnyDeviceDefinition;
  /** Live reachability and command state of a device, as on its widget. */
  statusOf: (group: MapGroup, device: Device) => { online: boolean; pending: boolean };
  onOpenDevice: (target: string, deviceId: string) => void;
  onOpenController: (target: string) => void;
}

const CENTRAL = 'central';
const SIZE = { device: 52, controller: 64, central: 76 } as const;
const RING_MAX = 12;
const MAX_FIT_ZOOM = 1.1;
/** Below this zoom the names under the icons are hidden (the group names stay). */
const NODE_LABEL_MIN_ZOOM = 0.4;

// Placeholder background until a group's plan is drawn (an empty value would break Cytoscape's style).
const NO_PLAN = 'data:image/svg+xml;charset=utf-8,' + encodeURIComponent('<svg xmlns="http://www.w3.org/2000/svg" width="1" height="1"/>');

const groupId = (target: string) => `g:${target}`;
const controllerId = (target: string) => `c:${target}`;
const deviceNodeId = (target: string, id: string) => `d:${target}:${id}`;

/** Ring radius around a controller: grows with its devices; above 12 an inner and an outer ring. */
function ringRadius(count: number) {
  return count <= RING_MAX ? Math.max(150, 50 + count * 26) : Math.max(280, 50 + Math.ceil(count * 0.6) * 26);
}

/** Direction of each group from the central: one to the right, two left and right, more evenly around
 *  (four make a 2×2 square). */
function groupAngle(index: number, count: number) {
  if (count === 1) return 0;
  if (count === 2) return Math.PI + index * Math.PI;
  return Math.PI + Math.PI / count + (index * 2 * Math.PI) / count;
}

type Point = { x: number; y: number };

/** The group of the controller running on the central, if the user can see it. */
export function centralGroup(groups: MapGroup[]) {
  return groups.find(group => group.controller.central);
}

/** Devices on a ring around their controller; `toward` is the direction kept free (the half-step offset). */
function ring(pos: Record<string, Point>, group: MapGroup, center: Point, toward: number) {
  const list = group.devices;
  const radius = ringRadius(list.length);
  const innerCount = list.length > RING_MAX ? Math.floor(list.length * 0.4) : 0;
  list.forEach((device, j) => {
    const inner = j < innerCount;
    const position = inner ? j : j - innerCount;
    const total = inner ? innerCount : list.length - innerCount;
    const r = inner ? radius * 0.52 : radius;
    const a = toward + (position / total) * Math.PI * 2 + (inner ? 0 : Math.PI / total);
    pos[deviceNodeId(group.target, device.id)] = { x: center.x + Math.cos(a) * r, y: center.y + Math.sin(a) * r };
  });
}

/**
 * Fixed layout: the central's controller in the middle with its own devices around it (or a bare central
 * node when the user cannot see that controller); the other groups around it on an ellipse shaped like
 * the drawing area, only as far out as needed for no overlap.
 */
function positions(groups: MapGroup[], aspect: number) {
  const pos: Record<string, Point> = {};
  const hub = centralGroup(groups);
  const others = groups.filter(group => group !== hub);
  if (hub) {
    pos[controllerId(hub.target)] = { x: 0, y: 0 };
    ring(pos, hub, { x: 0, y: 0 }, -Math.PI / 2);
  } else {
    pos[CENTRAL] = { x: 0, y: 0 };
  }
  const hubExtent = hub ? ringRadius(hub.devices.length) + 110 : 90;
  const extents = others.map(group => ringRadius(group.devices.length) + 110);
  const stretch = Math.min(2.2, Math.max(0.45, aspect));
  const sx = Math.sqrt(stretch), sy = 1 / Math.sqrt(stretch);
  const centers = (distance: number) => others.map((_, index) => {
    const angle = groupAngle(index, others.length);
    return { x: Math.cos(angle) * distance * sx, y: Math.sin(angle) * distance * sy };
  });
  const clear = (points: Point[]) => points.every((p, i) =>
    Math.hypot(p.x, p.y) >= extents[i] + hubExtent + 40
    && points.every((q, j) => j <= i || Math.hypot(p.x - q.x, p.y - q.y) >= extents[i] + extents[j] + 40));
  let distance = 200;
  while (!clear(centers(distance)) && distance < 20000) distance *= 1.05;
  centers(distance).forEach((center, index) => {
    pos[controllerId(others[index].target)] = center;
    // The ring leaves its gap toward the central.
    ring(pos, others[index], center, Math.atan2(center.y, center.x) + Math.PI);
  });
  return pos;
}

interface Colors { primary: string; paper: string; text: string; muted: string; disabled: string; line: string; planOpacity: number }

function graphStyle(c: Colors, fontFamily: string): StylesheetStyle[] {
  // Typed loosely: the bundled typings lag behind Cytoscape (e.g. a compound node's padding).
  const sheet: { selector: string; style: Record<string, unknown> }[] = [
    { selector: 'node.grp', style: {
      shape: 'round-rectangle', padding: '64px', 'background-opacity': 0, 'border-width': 0,
      'background-image': 'data(plan)', 'background-fit': 'cover', 'background-image-opacity': c.planOpacity,
      label: 'data(label)', 'text-valign': 'bottom', 'text-halign': 'center', 'text-margin-y': 10,
      'font-family': fontFamily, 'font-size': 14, 'font-weight': 700, color: c.muted, events: 'no',
    } },
    // The visible nodes are React buttons over the canvas; these only hold the place and the edges.
    // A group above the central has its name on top, so the link to the central does not cross it.
    { selector: 'node.grp.label-top', style: { 'text-valign': 'top', 'text-margin-y': -10 } },
    { selector: 'node.dot', style: { 'background-opacity': 0, 'border-width': 0, label: '', events: 'no' } },
    { selector: 'node.device', style: { width: SIZE.device, height: SIZE.device } },
    { selector: 'node.controller', style: { width: SIZE.controller, height: SIZE.controller, shape: 'round-rectangle' } },
    { selector: 'node.central, node.controller.hub', style: { width: SIZE.central, height: SIZE.central, shape: 'round-rectangle' } },
    { selector: 'edge', style: { width: 2, 'line-color': c.line, 'curve-style': 'straight', 'line-cap': 'round', events: 'no' } },
    { selector: 'edge.off', style: { 'line-color': c.disabled, 'line-style': 'dashed', 'line-dash-pattern': [6, 6] } },
    { selector: 'edge.trunk', style: { width: 4, 'line-color': c.primary, 'line-style': 'dashed', 'line-dash-pattern': [14, 7] } },
    { selector: 'edge.trunk.off', style: { width: 3, 'line-color': c.disabled, 'line-dash-pattern': [4, 8] } },
  ];
  return sheet as unknown as StylesheetStyle[];
}

/** Network map of the home: the central and its controllers with their devices. */
export default function NetworkMap({ groups, definitionOf, statusOf, onOpenDevice, onOpenController }: NetworkMapProps) {
  const t = useMessages(appMessages);
  const pt = useMessages(platformMessages);
  const localized = useLocalized();
  const theme = useTheme();
  const { mode, systemMode } = useColorScheme();
  const scheme = (mode === 'system' ? systemMode : mode) === 'dark' ? 'dark' : 'light';
  // With CSS variables the theme holds both schemes; the canvas needs the active one's real colours.
  const schemes = (theme as unknown as { colorSchemes?: Partial<Record<'light' | 'dark', { palette: typeof theme.palette }>> }).colorSchemes;
  const palette = schemes?.[scheme]?.palette ?? theme.palette;
  const colors = useMemo<Colors>(() => ({
    primary: palette.primary.main, paper: palette.background.paper, text: palette.text.primary,
    muted: palette.text.secondary, disabled: palette.text.disabled,
    line: scheme === 'dark' ? '#485753' : '#b9c3bf', planOpacity: scheme === 'dark' ? 0.18 : 0.32,
  }), [palette, scheme]);

  const container = useRef<HTMLDivElement>(null);
  const cyRef = useRef<Core | null>(null);
  const [view, setView] = useState<{ zoom: number; at: Record<string, { x: number; y: number }> }>({ zoom: 1, at: {} });

  // Positions of the React nodes follow the canvas, read once per frame at most.
  const frame = useRef(0);
  const sync = useCallback(() => {
    if (frame.current) return;
    frame.current = requestAnimationFrame(() => {
      frame.current = 0;
      const cy = cyRef.current;
      if (!cy) return;
      const at: Record<string, { x: number; y: number }> = {};
      cy.nodes('.dot').forEach(node => { at[node.id()] = node.renderedPosition(); });
      // Group names stay readable when zoomed out (about 12 px on screen at least).
      cy.nodes('.grp').style('font-size', Math.max(14, 12 / cy.zoom()));
      setView({ zoom: cy.zoom(), at });
    });
  }, []);

  const fit = useCallback(() => {
    const cy = cyRef.current;
    if (!cy) return;
    cy.fit(undefined, 48);
    if (cy.zoom() > MAX_FIT_ZOOM) {
      cy.zoom(MAX_FIT_ZOOM);
      cy.center();
    }
  }, []);

  // The canvas: created once.
  useEffect(() => {
    if (!container.current) return;
    const cy = cytoscape({
      container: container.current, elements: [], style: graphStyle(colors, theme.typography.fontFamily ?? 'sans-serif'),
      minZoom: 0.12, maxZoom: 2, wheelSensitivity: 0.3,
      autoungrabify: true, boxSelectionEnabled: false, autounselectify: true,
    });
    cyRef.current = cy;
    cy.on('viewport resize', sync);
    const observer = new ResizeObserver(() => { cy.resize(); sync(); });
    observer.observe(container.current);
    // Flowing dashes on the links of reachable controllers; none when the OS asks for less motion.
    const reduce = window.matchMedia('(prefers-reduced-motion: reduce)');
    let offset = 0, running = true, raf = 0;
    const tick = () => {
      if (!running) return;
      if (!reduce.matches) {
        offset -= 0.6;
        cy.edges('.trunk.flow').style('line-dash-offset', offset);
      }
      raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => {
      running = false;
      cancelAnimationFrame(raf);
      cancelAnimationFrame(frame.current);
      frame.current = 0;
      observer.disconnect();
      cy.destroy();
      cyRef.current = null;
    };
  }, [sync]); // eslint-disable-line react-hooks/exhaustive-deps -- the style follows in its own effect

  // Which nodes exist (not their state): the layout is rebuilt only when this changes.
  const structure = groups.map(group => `${group.target}${group.controller.central ? '*' : ''}:${group.devices.map(device => device.id).join(',')}`).join('|');
  const hubGroup = centralGroup(groups);
  const groupsRef = useRef(groups);
  groupsRef.current = groups;
  const statusRef = useRef(statusOf);
  statusRef.current = statusOf;

  useEffect(() => {
    const cy = cyRef.current;
    if (!cy) return;
    const current = groupsRef.current;
    // The central's own controller is the root; without access to it, a bare central node stands in.
    const hub = centralGroup(current);
    const root = hub ? controllerId(hub.target) : CENTRAL;
    const elements: ElementDefinition[] = hub ? [] : [{ group: 'nodes', data: { id: CENTRAL }, classes: 'dot central' }];
    for (const group of current) {
      elements.push({ group: 'nodes', data: { id: groupId(group.target), label: '', plan: NO_PLAN }, classes: "grp controller-grp" });
      elements.push({ group: 'nodes', data: { id: controllerId(group.target), parent: groupId(group.target) },
        classes: group === hub ? 'dot controller hub' : 'dot controller' });
      if (group !== hub) {
        elements.push({ group: 'edges', data: { id: `t:${group.target}`, source: root, target: controllerId(group.target) }, classes: 'trunk' });
      }
      for (const device of group.devices) {
        const id = deviceNodeId(group.target, device.id);
        elements.push({ group: 'nodes', data: { id, parent: groupId(group.target) }, classes: 'dot device' });
        elements.push({ group: 'edges', data: { id: `e:${id}`, source: controllerId(group.target), target: id } });
      }
    }
    cy.batch(() => {
      cy.elements().remove();
      cy.add(elements);
    });
    const layout = positions(current, cy.width() / Math.max(1, cy.height()));
    cy.layout({ name: 'preset', positions: layout, fit: false }).run();
    // Floor plans behind the controllers, sized by their group.
    for (const group of current) {
      const node = cy.getElementById(groupId(group.target));
      node.toggleClass('label-top', layout[controllerId(group.target)].y < -1);
      const box = node.boundingBox({ includeLabels: false });
      node.data('plan', floorPlanUrl(seedOf(group.target), group.devices.length, box.w, box.h));
    }
    fit();
    sync();
  }, [structure, fit, sync]);

  // Live state that only restyles: reachability of controllers and devices, group labels.
  const liveKey = groups.map(group => `${group.target}:${group.name}:${group.controller.online ? 1 : 0}:`
    + group.devices.map(device => (statusOf(group, device).online ? 1 : 0)).join('')).join('|');
  useEffect(() => {
    const cy = cyRef.current;
    if (!cy) return;
    cy.batch(() => {
      for (const group of groupsRef.current) {
        cy.getElementById(groupId(group.target)).data('label', t('groupLabel', { name: group.name, count: group.devices.length }));
        const hubOnline = centralGroup(groupsRef.current)?.controller.online ?? true;
        cy.getElementById(`t:${group.target}`).classes(group.controller.online && hubOnline ? 'trunk flow' : 'trunk off');
        for (const device of group.devices) {
          const id = deviceNodeId(group.target, device.id);
          cy.getElementById(`e:${id}`).classes(statusRef.current(group, device).online ? '' : 'off');
        }
      }
    });
  }, [liveKey, structure, t]);

  // Colours follow the light/dark scheme.
  useEffect(() => {
    const cy = cyRef.current;
    if (!cy) return;
    cy.style(graphStyle(colors, theme.typography.fontFamily ?? 'sans-serif'));
  }, [colors, theme.typography.fontFamily]);

  const zoomBy = (factor: number) => {
    const cy = cyRef.current;
    if (!cy) return;
    cy.animate({ zoom: { level: cy.zoom() * factor, renderedPosition: { x: cy.width() / 2, y: cy.height() / 2 } }, duration: 180 });
  };

  // Labels never render below ~11 px; the second line appears from 100% zoom.
  const zoom = view.zoom;
  const detail = zoom >= 1;
  // Zoomed far out the nodes show only their icons; the group names on the canvas stay.
  const nodeLabels = zoom >= NODE_LABEL_MIN_ZOOM;
  const labelSize = (base: number) => Math.max(base, 11 / zoom);

  function placed(id: string, size: number, child: ReactNode) {
    const at = view.at[id];
    if (!at) return null;
    return (
      <Box key={id} sx={{ position: 'absolute', left: at.x, top: at.y, width: 0, height: 0 }}>
        <Box sx={{ position: 'absolute', left: 0, top: 0, width: 140, display: 'flex', flexDirection: 'column', alignItems: 'center',
          transform: `translate(-50%, ${-size / 2}px) scale(${zoom})`, transformOrigin: `50% ${size / 2}px` }}>
          {child}
        </Box>
      </Box>
    );
  }

  function label(name: string, second: string | undefined, size: number, tone: 'normal' | 'offline' = 'normal', bold = false) {
    return (
      <Box sx={{ mt: 0.75, px: 0.75, py: 0.125, borderRadius: 1, bgcolor: 'background.paper', opacity: 0.94, textAlign: 'center',
        // The text keeps a readable size when zoomed out, so its box widens with it (no letter-by-letter wrapping).
        maxWidth: 140 * Math.max(1, 0.85 / zoom), width: 'max-content', pointerEvents: 'none' }}>
        <Typography component="span" sx={{ fontSize: labelSize(size), fontWeight: bold ? 700 : 600, lineHeight: 1.25,
          overflow: 'hidden', textOverflow: 'ellipsis', display: '-webkit-box', WebkitLineClamp: 2, WebkitBoxOrient: 'vertical' }}>{name}</Typography>
        {detail && second && (
          <Typography component="span" sx={{ display: 'block', fontSize: labelSize(size - 1), lineHeight: 1.25,
            color: tone === 'offline' ? 'text.disabled' : 'text.secondary', whiteSpace: 'nowrap' }}>{second}</Typography>
        )}
      </Box>
    );
  }

  const nodeSx = (size: number, round: boolean, online: boolean) => ({
    width: size, height: size, borderRadius: round ? '50%' : '18px', position: 'relative', pointerEvents: 'auto',
    bgcolor: 'background.paper', border: 3, borderStyle: online ? 'solid' : 'dashed',
    borderColor: online ? 'primary.main' : 'text.disabled', display: 'grid', placeItems: 'center',
    boxShadow: `0 0 0 4px ${colors.paper}`, transition: 'box-shadow 150ms',
    '&:hover, &.Mui-focusVisible': { boxShadow: `0 0 0 4px ${colors.paper}, 0 0 0 9px ${colors.primary}33` },
  });

  const badge = (content: ReactNode) => (
    <Box sx={{ position: 'absolute', right: -6, bottom: -6, width: 20, height: 20, borderRadius: '50%', bgcolor: 'background.paper',
      display: 'grid', placeItems: 'center', boxShadow: 1 }}>{content}</Box>
  );

  return (
    <Box component="section" aria-label={t('mapLabel')}>
      <Box sx={{ position: 'relative', height: { xs: 460, sm: 'clamp(480px, 66vh, 820px)' }, overflow: 'hidden', borderRadius: 3,
        border: 1, borderColor: 'divider', bgcolor: 'background.paper' }}>
        <Box ref={container} sx={{ position: 'absolute', inset: 0 }} />
        <Box sx={{ position: 'absolute', inset: 0, pointerEvents: 'none' }}>
          {!hubGroup && placed(CENTRAL, SIZE.central, (
            <>
              <Tooltip title={t('centralNodeHint')}>
                <Box role="img" aria-label={t('centralNode')} sx={{ ...nodeSx(SIZE.central, false, true), bgcolor: 'primary.main',
                  color: 'primary.contrastText', borderRadius: '22px' }}>
                  <HubOutlined sx={{ fontSize: 34 }} />
                </Box>
              </Tooltip>
              {label(t('centralNode'), undefined, 14, 'normal', true)}
            </>
          ))}
          {groups.map(group => (
            <Box key={group.target} component="ul" aria-label={group.name} sx={{ listStyle: 'none', m: 0, p: 0 }}>
              <li>
                {(() => {
                  // The central's own controller: larger, filled, with the "Central" role under its name.
                  const isHub = group === hubGroup;
                  const size = isHub ? SIZE.central : SIZE.controller;
                  const online = group.controller.online;
                  return placed(controllerId(group.target), size, (
                    <>
                      <Tooltip title={isHub ? t('centralNodeHint') : ''}>
                        <ButtonBase onClick={() => onOpenController(group.target)} aria-label={pt('openFullView', { name: group.name })}
                          sx={{ ...nodeSx(size, false, online), color: online ? 'primary.main' : 'text.disabled',
                            ...(isHub && online && { bgcolor: 'primary.main', color: 'primary.contrastText', borderRadius: '22px' }) }}>
                          {isHub ? <HubOutlined sx={{ fontSize: 34 }} /> : <MachineIcon system={group.controller.system} sx={{ fontSize: 30 }} />}
                          {!online && badge(<CloudOffOutlined aria-label={pt('offline')} sx={{ fontSize: 13, color: 'text.secondary' }} />)}
                        </ButtonBase>
                      </Tooltip>
                      {/* Zoomed far out the group's own name (on the canvas) is enough. */}
                      {nodeLabels && label(group.name, !online ? pt('offline') : isHub ? t('centralNode')
                        : pt('deviceCount', { count: group.devices.length, s: group.devices.length === 1 ? '' : 's' }),
                        isHub ? 14 : 13, online ? 'normal' : 'offline', true)}
                    </>
                  ));
                })()}
              </li>
              {group.devices.map(device => {
                const definition = definitionOf(device);
                const status = statusOf(group, device);
                const active = status.online && !!definition.isActive?.(device);
                const second = !status.online ? pt('offline') : definition.isActive ? (active ? pt('on') : pt('off')) : localized(kindLabelOf(definition, device));
                return (
                  <li key={device.id}>
                    {placed(deviceNodeId(group.target, device.id), SIZE.device, (
                      <>
                        <ButtonBase onClick={() => onOpenDevice(group.target, device.id)} aria-label={pt('openFullView', { name: device.name })}
                          sx={nodeSx(SIZE.device, true, status.online)}>
                          <DeviceIcon active={active} size={40}>{definition.icon(device, status.online)}</DeviceIcon>
                          {!status.online
                            ? badge(<CloudOffOutlined aria-label={pt('offline')} sx={{ fontSize: 13, color: 'text.secondary' }} />)
                            : status.pending && badge(<CircularProgress size={11} thickness={6} color="warning" aria-label={pt('pending')} />)}
                        </ButtonBase>
                        {nodeLabels && label(device.name, second, 12, status.online ? 'normal' : 'offline')}
                      </>
                    ))}
                  </li>
                );
              })}
            </Box>
          ))}
        </Box>
        <Stack spacing={0.75} sx={{ position: 'absolute', top: 12, right: 12 }}>
          {([['zoomIn', <Add key="i" />, () => zoomBy(1.25)], ['zoomOut', <Remove key="o" />, () => zoomBy(1 / 1.25)],
            ['zoomFit', <FitScreenOutlined key="f" />, fit]] as const).map(([key, icon, action]) => (
            <Tooltip key={key} title={t(key)} placement="left">
              <IconButton aria-label={t(key)} onClick={action}
                sx={{ bgcolor: 'background.paper', border: 1, borderColor: 'divider', borderRadius: 2, boxShadow: 1, '&:hover': { bgcolor: 'action.hover' } }}>
                {icon}
              </IconButton>
            </Tooltip>
          ))}
        </Stack>
      </Box>
      <Stack direction="row" spacing={2} useFlexGap flexWrap="wrap" alignItems="center" sx={{ mt: 1.25, color: 'text.secondary' }}>
        <Stack direction="row" spacing={0.75} alignItems="center">
          <Box sx={{ width: 14, height: 14, borderRadius: '50%', border: 2.5, borderColor: 'primary.main' }} />
          <Typography variant="caption">{t('legendOnline')}</Typography>
        </Stack>
        <Stack direction="row" spacing={0.75} alignItems="center">
          <Box sx={{ width: 14, height: 14, borderRadius: '50%', border: 2.5, borderStyle: 'dashed', borderColor: 'text.disabled' }} />
          <Typography variant="caption">{t('legendOffline')}</Typography>
        </Stack>
        <Stack direction="row" spacing={0.75} alignItems="center">
          <Box sx={{ width: 24, borderTop: 3, borderTopStyle: 'dashed', borderColor: 'primary.main' }} />
          <Typography variant="caption">{t('legendLink')}</Typography>
        </Stack>
      </Stack>
      <Typography variant="body2" color="text.secondary" mt={0.75}>{t('mapHint')}</Typography>
    </Box>
  );
}
