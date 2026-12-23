/**
 * The built-in Screen backgrounds: our own SVGs (drawn here, nothing downloaded), as CSS backgrounds. Each is a
 * calm field of colour, so the glass tiles above it stay readable.
 */
import type { BuiltinBackground } from './screenTypes';

const AURORA = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1600 1000" preserveAspectRatio="xMidYMid slice">
<defs>
<linearGradient id="sky" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#0b1d2a"/><stop offset="1" stop-color="#123a3f"/></linearGradient>
<filter id="soft" x="-50%" y="-50%" width="200%" height="200%"><feGaussianBlur stdDeviation="90"/></filter>
</defs>
<rect width="1600" height="1000" fill="url(#sky)"/>
<g filter="url(#soft)" opacity="0.85">
<ellipse cx="380" cy="260" rx="420" ry="170" fill="#1f9e86"/>
<ellipse cx="1050" cy="180" rx="460" ry="150" fill="#3fb6a0"/>
<ellipse cx="1300" cy="620" rx="380" ry="200" fill="#2a6f9e"/>
<ellipse cx="520" cy="780" rx="420" ry="180" fill="#185f5c"/>
</g>
</svg>`;

const DUSK = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1600 1000" preserveAspectRatio="xMidYMid slice">
<defs>
<linearGradient id="sky" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#2b2350"/><stop offset="0.55" stop-color="#b4567a"/><stop offset="1" stop-color="#f0a35e"/></linearGradient>
<filter id="soft" x="-100%" y="-100%" width="300%" height="300%"><feGaussianBlur stdDeviation="40"/></filter>
</defs>
<rect width="1600" height="1000" fill="url(#sky)"/>
<circle cx="1180" cy="640" r="150" fill="#ffd9a0" opacity="0.55" filter="url(#soft)"/>
<path d="M0 760 C 260 680 480 720 720 780 S 1180 860 1600 740 V1000 H0 Z" fill="#5a2f55" opacity="0.75"/>
<path d="M0 860 C 300 800 620 840 900 900 S 1340 960 1600 880 V1000 H0 Z" fill="#3a2142" opacity="0.9"/>
</svg>`;

const SLATE = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1600 1000" preserveAspectRatio="xMidYMid slice">
<defs>
<linearGradient id="base" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#dfe6e9"/><stop offset="1" stop-color="#b8c4ca"/></linearGradient>
</defs>
<rect width="1600" height="1000" fill="url(#base)"/>
<g fill="#ffffff" opacity="0.35">
<polygon points="0,0 620,0 260,520"/>
<polygon points="1600,0 1600,640 980,0"/>
<polygon points="300,1000 900,560 1400,1000"/>
</g>
<g fill="#7a8f99" opacity="0.18">
<polygon points="620,0 980,0 900,560 260,520"/>
<polygon points="1600,640 1600,1000 1400,1000 900,560"/>
</g>
</svg>`;

const SVGS: Record<BuiltinBackground, string> = { aurora: AURORA, dusk: DUSK, slate: SLATE };

/** The built-in background as an image address (an SVG data URL). */
export function builtinBackgroundSource(id: BuiltinBackground) {
  return `data:image/svg+xml;charset=utf-8,${encodeURIComponent(SVGS[id] ?? SVGS.aurora)}`;
}

export function builtinBackgroundUrl(id: BuiltinBackground) {
  return `url("${builtinBackgroundSource(id)}")`;
}

/** The image address of a Screen's `background` value ("builtin:<id>" or "image:<id>", served by the central). */
export function screenBackgroundSource(value: string, imageUrl: (imageId: string) => string) {
  if (value.startsWith('image:')) return imageUrl(value.slice(6));
  return builtinBackgroundSource(value.slice(8) as BuiltinBackground);
}

/** The same as a CSS background. */
export function screenBackground(value: string, imageUrl: (imageId: string) => string) {
  return `url("${screenBackgroundSource(value, imageUrl)}")`;
}

/** Whether a picture is light or dark on the whole (its mean luminance), measured in the browser on a tiny copy;
 * null while it loads or when it cannot be read. */
export function measureTone(source: string): Promise<'light' | 'dark' | null> {
  return new Promise(resolve => {
    const image = new Image();
    image.onload = () => {
      try {
        const canvas = document.createElement('canvas');
        canvas.width = canvas.height = 24;
        const context = canvas.getContext('2d');
        if (!context) return resolve(null);
        context.drawImage(image, 0, 0, 24, 24);
        const data = context.getImageData(0, 0, 24, 24).data;
        let sum = 0;
        for (let index = 0; index < data.length; index += 4) {
          const [r, g, b] = [data[index], data[index + 1], data[index + 2]].map(value => {
            const channel = value / 255;
            return channel <= 0.04045 ? channel / 12.92 : ((channel + 0.055) / 1.055) ** 2.4;
          });
          sum += 0.2126 * r + 0.7152 * g + 0.0722 * b;
        }
        // 0.18 relative luminance is a mid grey: above it dark text reads better, below it light text.
        resolve(sum / (data.length / 4) > 0.18 ? 'light' : 'dark');
      } catch {
        resolve(null);
      }
    };
    image.onerror = () => resolve(null);
    image.src = source;
  });
}
