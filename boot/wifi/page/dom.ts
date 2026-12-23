/** What the two small pages of the machine (its Wi-Fi setup and the boot drive's) share. */

/** An element with its attributes and children; texts are only ever set as text, never as HTML. */
export function el<K extends keyof HTMLElementTagNameMap>(tag: K, attributes: Record<string, unknown> = {}, ...children: (Node | string)[]): HTMLElementTagNameMap[K] {
  const node: HTMLElementTagNameMap[K] = document.createElement(tag);
  Object.assign(node, attributes);
  node.append(...children);
  return node;
}

export function field(id: string, label: string, control: HTMLElement) {
  control.id = id;
  return [el('label', { htmlFor: id }, label), control];
}
