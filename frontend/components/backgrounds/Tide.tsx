"use client";

// Night sea: swells as fine strands rolling toward the viewer, moon glade, stars, glints.
// Own implementation (single fragment shader on ogl), inspired by ThreeUI's "Emberline Tide".
import { Mesh, Program, Renderer, Triangle } from "ogl";
import { useEffect, useRef } from "react";

const vertex = /* glsl */ `#version 300 es
in vec2 position;
in vec2 uv;
out vec2 vUv;
void main() {
  vUv = uv;
  gl_Position = vec4(position, 0.0, 1.0);
}`;

const fragment = /* glsl */ `#version 300 es
precision highp float;
in vec2 vUv;
out vec4 fragColor;
uniform float uTime;
uniform vec2 uRes;

const float HORIZON = -0.11;
const vec2 MOON = vec2(0.19, 0.16);
const vec3 SKY_TOP = vec3(0.035, 0.065, 0.13);
const vec3 HAZE = vec3(0.14, 0.2, 0.31);
const vec3 SEA = vec3(0.045, 0.075, 0.16);
const vec3 STRAND = vec3(0.62, 0.72, 0.9);
const vec3 HULL = vec3(0.012, 0.018, 0.035);

float sdBox(vec2 p, vec2 b) {
  vec2 d = abs(p) - b;
  return length(max(d, 0.0)) + min(max(d.x, d.y), 0.0);
}

float hash(vec2 p) {
  p = fract(p * vec2(123.34, 456.21));
  p += dot(p, p + 45.32);
  return fract(p.x * p.y);
}

// Anti-aliased iso-lines of s; fades out where lines get denser than a pixel.
float strands(float s) {
  float w = fwidth(s);
  float line = 1.0 - min(abs(fract(s - 0.5) - 0.5) / (w * 1.1), 1.0);
  return line * clamp(1.4 - w * 2.2, 0.0, 1.0);
}

void main() {
  float aspect = uRes.x / uRes.y;
  vec2 p = (vUv - 0.5) * vec2(aspect, 1.0);
  float t = uTime;
  vec2 moon = vec2(MOON.x * min(aspect, 1.8), MOON.y);
  vec3 col;

  // Tanker at rest mid-distance in the moon glade; its slick trails back from the stern.
  float shipZ = 9.0;
  float shipWX = (moon.x - 0.05) * shipZ;
  float sternWX = shipWX + 0.5;

  if (p.y > HORIZON) {
    // Sky
    float k = (p.y - HORIZON) / (0.5 - HORIZON);
    col = mix(HAZE, SKY_TOP, smoothstep(0.0, 0.9, k));

    float d = length(p - moon);
    col += vec3(0.55, 0.62, 0.78) * (exp(-d * 7.0) * 0.28 + exp(-d * 30.0) * 0.25);
    col = mix(col, vec3(0.97, 0.98, 1.0), smoothstep(0.019, 0.016, d));

    vec2 cell = floor(p * 90.0);
    float h = hash(cell);
    if (h > 0.972) {
      vec2 star = (cell + 0.2 + 0.6 * vec2(hash(cell + 3.1), hash(cell + 7.7))) / 90.0;
      float tw = 0.6 + 0.4 * sin(t * (1.0 + h * 3.0) + h * 80.0);
      float s = smoothstep(0.0022, 0.0, length(p - star)) * tw;
      col += vec3(0.85, 0.9, 1.0) * s * smoothstep(0.0, 0.25, k) * (0.4 + 0.6 * fract(h * 37.0));
    }
  } else {
    // Sea, projected onto a ground plane: z = depth, wx = world x.
    float d = HORIZON - p.y;
    float z = 1.0 / d;
    float wx = p.x * z;

    // Long oblique swells travelling toward the viewer (phase moves with +t).
    float swell = 0.5 * sin(z * 0.55 + wx * 0.16 + t * 0.55 + 1.2 * sin(wx * 0.11 + t * 0.07))
                + 0.3 * sin(z * 0.95 - wx * 0.27 + t * 0.75)
                + 0.15 * sin(z * 1.9 + wx * 0.45 + t * 0.4);
    float crest = smoothstep(0.1, 0.7, swell);

    // Strands follow the swell surface; two families drift apart and rejoin into bundles.
    float surf = z + 1.3 * swell + 0.45 * sin(wx * 0.8 + z * 0.25 + t * 0.3);
    float s1 = (surf + 0.08 * sin(wx * 0.7 + t * 0.2)) * 14.0;
    float s2 = (surf + 0.35 * sin(wx * 0.5 - z * 0.3 + t * 0.15)) * 11.0;
    float bundle = 0.35 + 0.65 * smoothstep(-0.2, 0.8, sin(surf * 2.1 + wx * 0.1));

    // Oil slick: a static streak from the stern that widens and meanders toward the viewer.
    // Oil damps capillary waves, so strands and glints vanish inside it, as on SAR imagery.
    // Centre line follows a view ray from the stern (wx = k * z), so on screen it falls
    // toward the viewer and fans out instead of being flattened by perspective.
    float behind = shipZ - z;
    float cx = (sternWX / shipZ + 0.012 * behind) * z + 0.12 * sin(behind * 0.8 + 0.6) * behind;
    float side = wx - cx;
    float halfW = (0.1 + 0.11 * max(behind, 0.0)) * (1.0 + 0.2 * sin(z * 2.7 + wx * 1.9) + 0.1 * sin(z * 6.1 - wx * 3.3));
    float slick = smoothstep(halfW, halfW * 0.5, abs(side))
                * smoothstep(-0.1, 0.25, behind) * smoothstep(6.5, 3.5, behind);

    float lines = (strands(s1) * 0.75 + strands(s2) * 0.55) * bundle * (1.0 - 0.85 * slick);

    float gx = p.x - moon.x;
    float glade = exp(-abs(gx) / (0.025 + d * 0.8));

    float fog = exp(-d * 9.0);
    col = mix(SEA, HAZE, fog);
    col += STRAND * lines * (0.18 + 0.75 * crest + 1.1 * glade * (0.35 + crest));
    col += vec3(0.8, 0.85, 1.0) * glade * exp(-d * 40.0) * 0.5;

    col = mix(col, SEA * 0.35, 0.8 * slick * (1.0 - fog));
    float rim = slick * (1.0 - slick) * 4.0;
    vec3 sheen = mix(vec3(0.5), 0.5 + 0.5 * cos(6.2832 * (vec3(0.0, 0.33, 0.67) + behind * 0.35 + wx * 1.2)), 0.45);
    col += sheen * rim * (0.012 + 0.035 * glade) * (1.0 - fog);

    // Glints: round screen-space points, denser toward the viewer, brighter in the glade.
    vec2 gq = p * 55.0;
    vec2 gc = floor(gq);
    float gh = hash(gc);
    if (gh > 0.9 - 0.25 * smoothstep(0.03, 0.35, d)) {
      vec2 gp = gc + 0.2 + 0.6 * vec2(hash(gc + 1.7), hash(gc + 9.2));
      float tw = 0.5 + 0.5 * sin(t * (1.2 + gh * 3.0) + gh * 60.0);
      float dotv = smoothstep(0.12, 0.0, length(gq - gp)) * tw * (0.45 + 1.2 * glade + 0.5 * crest);
      col += vec3(0.85, 0.9, 1.0) * dotv * (1.0 - fog) * (1.0 - slick);
    }
  }

  // Container ship in profile, bow to the left: raked bow, stepped container stacks,
  // bridge tower with wings and funnel aft, plus a few stacks behind it.
  vec2 shipAt = vec2(shipWX / shipZ, HORIZON - 1.0 / shipZ);
  vec2 q = (p - shipAt) / (0.5 / shipZ);
  float hull = sdBox(q - vec2(0.0, 0.05), vec2(1.25, 0.07));
  hull = max(hull, dot(q - vec2(-1.05, -0.02), normalize(vec2(-0.14, -0.2)))); // raked bow
  hull = max(hull, dot(q - vec2(1.12, -0.02), normalize(vec2(0.14, -0.08))));  // stern
  float tower = sdBox(q - vec2(0.6, 0.3), vec2(0.08, 0.18));
  float wings = sdBox(q - vec2(0.6, 0.45), vec2(0.15, 0.03));
  float funnel = sdBox(q - vec2(0.67, 0.54), vec2(0.035, 0.06));
  float masts = min(sdBox(q - vec2(0.54, 0.55), vec2(0.007, 0.07)), sdBox(q - vec2(-1.02, 0.22), vec2(0.007, 0.1)));
  float body = min(min(hull, min(tower, wings)), min(funnel, masts));

  // Container bays: fore (14 bays) and aft of the bridge (3 bays), heights vary per bay.
  float fore = floor((q.x + 0.95) / 0.1);
  float aftBay = floor((q.x - 0.74) / 0.1);
  float bay = fore >= 0.0 && fore < 14.0 ? fore : (aftBay >= 0.0 && aftBay < 3.0 ? 20.0 + aftBay : -1.0);
  float stacks = 10.0;
  if (bay >= 0.0) {
    float h = 0.08 + 0.035 * floor(hash(vec2(bay, 3.0)) * 3.0);
    float cxBay = bay < 20.0 ? -0.9 + fore * 0.1 : 0.79 + aftBay * 0.1;
    stacks = sdBox(q - vec2(cxBay, 0.12 + h * 0.5), vec2(0.046, h * 0.5));
  }

  // Clamp: the bay lookup jumps at bay edges, and an unclamped fwidth there paints full-height seams.
  float aaB = min(fwidth(body), 0.05);
  float aaS = min(fwidth(stacks), 0.05);
  col = mix(col, HULL, smoothstep(aaB, -aaB, body) * 0.94);
  // Containers: silhouette with a faint moonlit hint of their colours.
  vec3 boxTint = HULL + 0.07 * (0.5 + 0.5 * cos(6.2832 * (hash(vec2(bay, 7.0)) + vec3(0.0, 0.33, 0.67))));
  col = mix(col, boxTint, smoothstep(aaS, -aaS, stacks) * 0.94);

  col += HAZE * 0.22 * exp(-abs(p.y - HORIZON) * 35.0);
  col *= 1.0 - 0.35 * dot(vUv - 0.5, vUv - 0.5);
  fragColor = vec4(col, 1.0);
}`;

export default function Tide({ className = "", still = false }: { className?: string; still?: boolean }) {
  const hostRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const host = hostRef.current;
    if (!host) return;

    const renderer = new Renderer({ dpr: Math.min(window.devicePixelRatio || 1, 1.5), antialias: false });
    const gl = renderer.gl;
    if (!renderer.isWebgl2) return; // CSS background stays as the fallback
    gl.canvas.style.cssText = "position:absolute;inset:0;width:100%;height:100%;display:block";
    host.appendChild(gl.canvas);

    const program = new Program(gl, {
      vertex,
      fragment,
      uniforms: { uTime: { value: 12 }, uRes: { value: [1, 1] } },
    });
    const mesh = new Mesh(gl, { geometry: new Triangle(gl), program });
    const draw = () => renderer.render({ scene: mesh });

    const resize = () => {
      renderer.setSize(host.clientWidth, host.clientHeight);
      program.uniforms.uRes.value = [gl.canvas.width, gl.canvas.height];
      draw();
    };
    const ro = new ResizeObserver(resize);
    ro.observe(host);

    let raf = 0;
    let visible = false;
    const start = performance.now();
    const loop = (now: number) => {
      program.uniforms.uTime.value = 12 + (now - start) / 1000;
      draw();
      raf = requestAnimationFrame(loop);
    };
    const sync = () => {
      const run = visible && !document.hidden && !still;
      if (run && !raf) raf = requestAnimationFrame(loop);
      if (!run && raf) {
        cancelAnimationFrame(raf);
        raf = 0;
      }
    };
    const io = new IntersectionObserver(([entry]) => {
      visible = entry.isIntersecting;
      sync();
    });
    io.observe(host);
    document.addEventListener("visibilitychange", sync);

    return () => {
      cancelAnimationFrame(raf);
      ro.disconnect();
      io.disconnect();
      document.removeEventListener("visibilitychange", sync);
      gl.canvas.remove();
      gl.getExtension("WEBGL_lose_context")?.loseContext();
    };
  }, [still]);

  return (
    <div
      ref={hostRef}
      className={className}
      style={{ position: "absolute", inset: 0, background: "linear-gradient(180deg, #09111f 0%, #23324f 61%, #0b1428 100%)" }}
      aria-hidden="true"
    />
  );
}
