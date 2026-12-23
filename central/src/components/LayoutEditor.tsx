import {
  closestCenter, DndContext, DragOverlay, KeyboardSensor, PointerSensor, useSensor, useSensors,
  type CollisionDetection, type KeyboardCoordinateGetter, type DragEndEvent, type DragOverEvent, type DragStartEvent,
} from '@dnd-kit/core';
import { arrayMove, SortableContext, sortableKeyboardCoordinates, useSortable, verticalListSortingStrategy } from '@dnd-kit/sortable';
import { CSS } from '@dnd-kit/utilities';
import { Box, IconButton } from '@mui/material';
import DragIndicator from '@mui/icons-material/DragIndicator';
import { useRef, useState, type ReactNode } from 'react';
import { platformMessages, useMessages, WidgetCell, type WidgetSize } from '@george-home/shared-ui';
import { appMessages } from '../messages';

const locationId = (target: string) => `loc|${target}`;
const widgetId = (target: string, deviceId: string) => `dev|${target}|${deviceId}`;
const parse = (id: string) => {
  const [kind, target, deviceId] = id.split('|');
  return { kind, target, deviceId };
};

// Widgets of different sizes reflow through the CSS grid while dragging, so no item is shifted by transforms.
const noTransforms = () => null;

/** Widgets only collide with widgets of their own location; locations only with locations. Locations differ much in
/** Widgets only collide with widgets of their own location; locations only with locations. */
const groupPrefix = (id: string) => {
  const active = parse(id);
  return active.kind === 'loc' ? 'loc|' : `dev|${active.target}|`;
};

const sameGroupCollision: CollisionDetection = args => {
  const prefix = groupPrefix(String(args.active.id));
  return closestCenter({ ...args, droppableContainers: args.droppableContainers.filter(c => String(c.id).startsWith(prefix)) });
};

/** The keyboard's next place, among the same group only: a location's arrow key goes to the next location, not
 * onto a widget inside it (dnd-kit looks at every droppable). */
const sameGroupKeyboardCoordinates: KeyboardCoordinateGetter = (event, args) => {
  const { active, droppableContainers } = args.context;
  if (!active) return sortableKeyboardCoordinates(event, args);
  const prefix = groupPrefix(String(active.id));
  // The same kind of map (dnd-kit's own, a Map with getEnabled), with the group's entries only.
  const ContainersMap = droppableContainers.constructor as new (entries: Iterable<[unknown, unknown]>) => typeof droppableContainers;
  const scoped = new ContainersMap([...droppableContainers].filter(([id]) => String(id).startsWith(prefix)));
  return sortableKeyboardCoordinates(event, { ...args, context: { ...args.context, droppableContainers: scoped } });
};

function SortableLocation({ target, name, children }: { target: string; name: string; children: (handle: ReactNode) => ReactNode }) {
  const t = useMessages(appMessages);
  const { setNodeRef, setActivatorNodeRef, attributes, listeners, transform, transition, isDragging } = useSortable({ id: locationId(target) });
  const handle = (
    <IconButton ref={setActivatorNodeRef} {...attributes} {...listeners} aria-label={t('moveLocation', { name })}
      sx={{ cursor: 'grab', touchAction: 'none', ml: -1 }}>
      <DragIndicator />
    </IconButton>
  );
  return (
    <Box ref={setNodeRef} style={{ transform: CSS.Translate.toString(transform), transition }}
      sx={{ position: 'relative', zIndex: isDragging ? 2 : 'auto',
        '& > .MuiCard-root': isDragging ? { boxShadow: 12, borderColor: 'primary.main' } : undefined }}>
      {children(handle)}
    </Box>
  );
}

export function SortableWidget({ target, deviceId, name, size, children }: {
  target: string; deviceId: string; name: string; size: WidgetSize; children: ReactNode;
}) {
  const t = useMessages(platformMessages);
  const { setNodeRef, attributes, listeners, isDragging } = useSortable({ id: widgetId(target, deviceId) });
  return (
    <WidgetCell ref={setNodeRef} size={size} {...attributes} {...listeners} aria-label={t('dragHandle', { name })}
      data-sortable-id={widgetId(target, deviceId)} style={{ touchAction: 'none' }}>
      {isDragging ? (
        // Where the widget will land; the widget itself follows the pointer in the overlay.
        <Box sx={{ height: '100%', borderRadius: 1.5, border: 2, borderStyle: 'dashed', borderColor: 'primary.main', bgcolor: 'action.hover' }} />
      ) : children}
    </WidgetCell>
  );
}

export interface EditableLocation {
  target: string;
  name: string;
  deviceIds: string[];
}

/**
 * Drag-and-drop layout editing. Widgets reorder live within their location;
 * locations reorder by their handle. Each finished drag is saved.
 */
export function LayoutEditor({ locations, renderWidget, renderLocation, onSaveLocations, onSaveDevices }: {
  locations: EditableLocation[];
  /** The widget as it looks in edit mode, shown lifted under the pointer while dragging. */
  renderWidget: (target: string, deviceId: string) => ReactNode;
  renderLocation: (location: EditableLocation, handle: ReactNode) => ReactNode;
  onSaveLocations: (order: string[]) => void;
  onSaveDevices: (target: string, order: string[]) => void;
}) {
  const [locationOrder, setLocationOrder] = useState(() => locations.map(location => location.target));
  const [deviceOrder, setDeviceOrder] = useState<Record<string, string[]>>(
    () => Object.fromEntries(locations.map(location => [location.target, location.deviceIds])));
  const [active, setActive] = useState<string | null>(null);
  const [activeSize, setActiveSize] = useState<{ width: number; height: number } | null>(null);
  const beforeDrag = useRef(deviceOrder);
  const sensors = useSensors(
    useSensor(PointerSensor, { activationConstraint: { distance: 6 } }),
    useSensor(KeyboardSensor, { coordinateGetter: sameGroupKeyboardCoordinates }),
  );
  const byTarget = new Map(locations.map(location => [location.target, location]));
  // Locations that appeared since editing started are appended.
  const orderedTargets = [...locationOrder.filter(target => byTarget.has(target)),
    ...locations.map(location => location.target).filter(target => !locationOrder.includes(target))];

  function onDragStart(event: DragStartEvent) {
    beforeDrag.current = deviceOrder;
    // dnd-kit measures the active node only after this event, so the size is read from the DOM.
    const node = document.querySelector(`[data-sortable-id="${window.CSS.escape(String(event.active.id))}"]`);
    const rect = node?.getBoundingClientRect();
    setActiveSize(rect ? { width: rect.width, height: rect.height } : null);
    setActive(String(event.active.id));
  }

  function onDragOver({ active: dragged, over }: DragOverEvent) {
    if (!over) return;
    const from = parse(String(dragged.id));
    const to = parse(String(over.id));
    if (from.kind !== 'dev' || to.kind !== 'dev' || from.target !== to.target || from.deviceId === to.deviceId) return;
    setDeviceOrder(current => {
      const ids = current[from.target];
      return { ...current, [from.target]: arrayMove(ids, ids.indexOf(from.deviceId), ids.indexOf(to.deviceId)) };
    });
  }

  function onDragEnd({ active: dragged, over }: DragEndEvent) {
    setActive(null);
    const from = parse(String(dragged.id));
    if (from.kind === 'loc') {
      const to = over && parse(String(over.id));
      if (!to || to.kind !== 'loc' || to.target === from.target) return;
      const next = arrayMove(orderedTargets, orderedTargets.indexOf(from.target), orderedTargets.indexOf(to.target));
      setLocationOrder(next);
      onSaveLocations(next);
    } else if (deviceOrder[from.target].join() !== beforeDrag.current[from.target].join()) {
      onSaveDevices(from.target, deviceOrder[from.target]);
    }
  }

  const activeInfo = active ? parse(active) : null;

  return (
    <DndContext sensors={sensors} collisionDetection={sameGroupCollision}
      onDragStart={onDragStart} onDragOver={onDragOver} onDragEnd={onDragEnd}
      onDragCancel={() => { setActive(null); setDeviceOrder(beforeDrag.current); }}>
      <SortableContext items={orderedTargets.map(locationId)} strategy={verticalListSortingStrategy}>
        {orderedTargets.map(target => {
          const location = byTarget.get(target)!;
          const ids = [...(deviceOrder[target] ?? []).filter(id => location.deviceIds.includes(id)),
            ...location.deviceIds.filter(id => !(deviceOrder[target] ?? []).includes(id))];
          return (
            <SortableLocation key={target} target={target} name={location.name}>
              {handle => (
                <SortableContext items={ids.map(id => widgetId(target, id))} strategy={noTransforms}>
                  {renderLocation({ ...location, deviceIds: ids }, handle)}
                </SortableContext>
              )}
            </SortableLocation>
          );
        })}
      </SortableContext>
      <DragOverlay dropAnimation={{ duration: 180, easing: 'ease-out' }}>
        {activeInfo?.kind === 'dev' && activeSize && (
          // The picked-up widget: real size, lifted (shadow, slight zoom and tilt), no wiggle.
          <Box sx={{ width: activeSize.width, height: activeSize.height, cursor: 'grabbing',
            transform: 'scale(1.04) rotate(1.5deg)', boxShadow: 16, borderRadius: 1.5,
            '& .MuiCard-root': { animation: 'none' } }}>
            {renderWidget(activeInfo.target, activeInfo.deviceId)}
          </Box>
        )}
      </DragOverlay>
    </DndContext>
  );
}
