import React from 'react';
import {AbsoluteFill, Img, staticFile} from 'remotion';
import {clamp, prog, eout, eio, lerp, rnd} from '../lib';

// Topic-neutral hand-painted watercolor: warm paper, dusk sky, soft pigment blooms.
const SERIF = "'NSERIF','Noto Serif SC','Songti SC',serif";
const SANS = "'NSC','Noto Sans SC',sans-serif";
const C = {
  ink: '#2c4a45', soft: '#5e7068', paper: '#f7f1e2', cream: '#fbf6e7', leaf: '#7fa07c',
  sky: '#9ccad6', rose: '#dd9a86', gold: '#e9bd72', dusk: '#254653', teal: '#3f7a6e',
};
const DARK_A = 'styles7/ghibli7_dark_a.jpg';
const DARK_B = 'styles7/ghibli7_dark_b.jpg';
const TITLE_PLATE = 'styles7/ghibli7_title.jpg';
const PAPER_PLATE = 'styles7/ghibli7_paper.jpg';

export const preset = (base: any, tx: (c: string, t?: string, size?: string) => any): any => {
  const fiber = (color: string): any => tx(color, 'tex/fiber.jpg');
  return {
    ...base,
    name: 'ghibli', title: 'ghibli', end: 'ghibli', propLook: 'watercolor',
    plates: [DARK_A, DARK_B], titlePlate: TITLE_PLATE, endPlate: TITLE_PLATE, paperPlate: PAPER_PLATE, bezel: {},
    crt: false, light: false, fg: 'none', glyph: '',
    ink: C.cream, ink2: 'rgba(47,91,84,.84)', acc: C.gold, accInk: C.ink,
    hot: C.teal, seq: [C.teal, '#d9876f', C.gold, C.leaf, '#6f9db0', '#9c86a8'],
    lux: {...base?.lux, light: 0.16, dust: 0.45, warm: false, vig: 0, grain: 0.025, bright: 1, still: false},
    pal: {...base?.pal, teal: '#4f8a80', steel: '#6f9db0', coral: '#d9876f', lime: C.gold, slate: C.dusk, cream: C.paper, gray: '#a3b3ad'},
    f: {title: SERIF, card: SERIF, num: SERIF, body: SANS, doc: SERIF, tok: SERIF},
    num: {color: '#fcf7ea', ext: false, glow: false, font: SERIF, weight: 700, ls: 1, scale: 1, kc: '#f7e7c2', cc: '#f6e6c6', phosphor: undefined},
    card: {
      r: 22, torn: false, tape: false, pin: false, frame: false, ruled: false, flat: true, tilt: 0.6, icon: 'watercolor', glow: undefined,
      base: {...fiber('#fbf6e7'), border: '2px solid rgba(47,79,74,.16)', boxShadow: 'inset 0 1px 0 rgba(255,255,250,.72)'},
      lit: {
        background: 'linear-gradient(155deg,#4a8177 0%,#31625b 58%,#29524d 100%)',
        border: '2px solid rgba(233,189,114,.82)', boxShadow: 'inset 0 1px 0 rgba(255,255,250,.2)',
      },
      dim: [94, 112, 104], on: [251, 246, 231], sdim: [122, 141, 132], son: [255, 224, 180],
    },
    paper: {
      bg: {...fiber('#fcf8ec'), boxShadow: 'inset 0 1px 0 rgba(255,255,250,.8)'}, r: 24, border: '2px solid rgba(47,79,74,.15)',
      hdr: 'transparent', hdrInk: C.ink, kick: C.soft,
      bar: 'linear-gradient(180deg,#6ea79c 0%,#2f6a60 100%)', blend: 'normal',
      val: C.ink, lab: '#3c5760', grid: 'rgba(44,74,69,.11)', axis: 'rgba(44,74,69,.55)', sub: '#82938c',
      font: SANS, titleFont: SERIF, flat: true, phosphor: false,
    },
    doc: {
      bg: {...fiber('#fcf7ea'), border: '2px solid rgba(47,79,74,.14)', boxShadow: 'inset 0 1px 0 rgba(255,255,250,.7)'},
      ink: '#26423d', meta: '#7b8c84', font: SERIF, tractor: false,
      hl: 'rgba(233,189,114,.46)', hlBlend: 'multiply', box: C.teal, under: '#d9876f',
    },
    panel: {
      bg: {background: 'linear-gradient(160deg, rgba(58,112,104,.95) 0%, rgba(37,70,83,.95) 100%)'}, r: 24,
      border: '2px solid rgba(233,189,114,.55)', shadow: '0 24px 55px rgba(18,40,48,.35)', torn: false, ticks: false, phosphor: false,
      strip: 'rgba(18,40,48,.26)', cell: undefined, rules: undefined, title: '#fcf7ea', tok: C.cream, op: 'rgba(247,231,194,.8)',
      hiBg: {background: 'linear-gradient(160deg,#f3d9a4,#e9bd72)'}, hiInk: C.ink, hiRing: undefined,
      lab: '#f3ead4', foot: 'rgba(251,246,231,.82)', arrow: 'rgba(251,246,231,.7)', icon: 'watercolor',
    },
    // Complete window vocabulary: no partial inherited ledger preset.
    ui: {
      mode: 'window',
      win: {...fiber('#fffcf4'), border: '2px solid rgba(47,79,74,.15)', boxShadow: 'inset 0 1px 0 rgba(255,255,250,.8)'},
      bar: {background: 'linear-gradient(90deg,#6f9fa6 0%,#8fbcb4 100%)', borderBottom: '2px solid rgba(47,79,74,.12)'},
      barInk: C.cream, r: 24, dots: false,
      field: 'rgba(255,255,251,.82)', fBorder: 'rgba(47,79,74,.20)', focus: C.teal,
      lab: C.soft, val: C.ink,
      res: 'linear-gradient(160deg, rgba(233,189,114,.38), rgba(221,154,134,.28))', resBorder: 'rgba(47,79,74,.15)',
      rt: '#8a5a44', num: '#2f5b54', total: '#2f5b54', lit: 'rgba(233,189,114,.28)',
      font: SANS, numFont: SERIF, shadow: '0 24px 54px rgba(30,62,58,.24)',
    },
    ent: {
      ring: 'linear-gradient(160deg,#f3d9a4,#d9876f)', bg: fiber(C.cream), nameInk: C.ink,
      strip: {background: 'linear-gradient(90deg,#4a8177,#31625b)'}, stripInk: C.cream,
    },
    pip: {ring: '#f3d9a8', rect: 'rgba(251,246,231,.92)'},
  };
};

const text = (v: any) => v == null || typeof v === 'boolean' ? '' : String(v);
const finite = (v: any, fallback: number) => typeof v === 'number' && Number.isFinite(v) ? v : fallback;
const units = (s: string) => Math.max(1, ...s.split('\n').map((line) =>
  Array.from(line).reduce((sum, ch) => sum + (/[\u2e80-\uffef]/.test(ch) ? 1 : /\s/.test(ch) ? 0.34 : 0.62), 0)));
const lineCount = (s: string) => Math.max(1, s.split('\n').length);
const marks = (s: string) => /^[?？!！。，,、…~～—\-]+$/.test(s);
const wrapText = (s: string, capacity: number) => {
  const lines: string[] = [];
  s.split('\n').forEach((source) => {
    let line = '', len = 0;
    Array.from(source).forEach((ch) => {
      const u = /[\u2e80-\uffef]/.test(ch) ? 1 : /\s/.test(ch) ? 0.34 : 0.62;
      if (line && len + u > capacity) {lines.push(line); line = ''; len = 0;}
      line += ch; len += u;
    });
    lines.push(line);
  });
  return lines;
};

const Brush: React.FC<{w: number; p: number; id: string; h?: number}> = ({w, p, id, h = 26}) => (
  <svg width={w} height={h} viewBox={`0 0 ${w} ${h}`} style={{display: 'block', overflow: 'visible', filter: 'drop-shadow(0 3px 8px rgba(18,42,50,.35))'}} aria-hidden="true">
    <defs>
      <linearGradient id={id} x1="0" y1="0" x2="1" y2="0">
        <stop offset="0" stopColor="#f8d49a" />
        <stop offset="0.55" stopColor="#efb47f" />
        <stop offset="1" stopColor="#e29679" />
      </linearGradient>
    </defs>
    <path d={`M${h * 0.45} ${h * 0.56} Q${w * 0.24} ${h * 0.3} ${w * 0.48} ${h * 0.56} T${w - h * 0.45} ${h * 0.5}`}
      fill="none" stroke={`url(#${id})`} strokeWidth={h * 0.5} strokeLinecap="round" pathLength={1} strokeDasharray={1} strokeDashoffset={1 - eio(p)} />
    <path d={`M${h * 0.7} ${h * 0.78} Q${w * 0.42} ${h * 0.52} ${w * 0.67} ${h * 0.74} T${w - h * 0.8} ${h * 0.68}`}
      fill="none" stroke="#f4c998" strokeWidth={h * 0.16} strokeLinecap="round" pathLength={1} strokeDasharray={1} strokeDashoffset={1 - eio(p)} opacity={0.5} />
  </svg>
);

type Row = {s: string; tail?: string; accent?: boolean; small?: boolean; delay: number};

const Heading: React.FC<any> = ({e, t, ending = false}) => {
  const dt = finite(t, 0) - finite(e.t, 0);
  const align: 'left' | 'center' = e.align === 'center' ? 'center' : 'left';
  const w = clamp(finite(e.w, 1680), 300, 1680);
  const left = align === 'center'
    ? clamp(finite(e.x, 960), 120 + w / 2, 1800 - w / 2) - w / 2
    : clamp(finite(e.x, 960) - w / 2, 120, 1800 - w);

  const l1 = ending ? '' : text(e.l1);
  const l2 = ending ? text(e.title ?? '下期再见') : text(e.l2);
  const l2b = ending ? '' : text(e.l2b);
  const qRaw = ending ? '' : (e.q === true ? '？' : text(e.q));
  const qPunct = qRaw && marks(qRaw) ? qRaw : '';
  const note = ending ? text(e.sub ?? e.l2 ?? '') : (qRaw && !qPunct ? qRaw : '');
  // A punctuation mark joins the last headline row in the warm accent; a phrase becomes a supporting deck.
  const rows: Row[] = [];
  if (l1) rows.push({s: l1, small: true, delay: 0.04});
  if (l2) rows.push({s: l2, tail: qPunct && !l2b ? qPunct : '', delay: l1 ? 0.16 : 0.06});
  if (l2b) rows.push({s: l2b, tail: qPunct, accent: true, delay: (l2 ? (l1 ? 0.28 : 0.18) : (l1 ? 0.16 : 0.06))});
  else if (qPunct && !l2 && l1) rows.push({s: qPunct, accent: true, delay: 0.28});
  if (!rows.length && !note) return null;

  const bigRows = rows.filter((r) => !r.small);
  const desired1 = clamp(finite(e.s1, ending ? 188 : 72), 20, 300);
  const desired2 = clamp(finite(e.s2, ending ? 188 : 184), 20, 320);
  const s1raw = rows.some((r) => r.small) ? Math.min(desired1, (w - 12) / units(l1)) : 0;
  const s2raw = bigRows.length
    ? Math.min(desired2, ...bigRows.map((r) => (w - 12) / units(r.s + (r.tail ?? ''))))
    : 0;
  const noteSize0 = 40;
  const noteW = Math.min(w, 960);
  const rowsAt = (k: number) => rows.reduce((sum, r) => sum + (r.small ? s1raw : s2raw) * k * 1.16 * lineCount(r.s + (r.tail ?? '')), 0)
    + Math.max(0, rows.length - 1) * 8 * k;
  const naturalH = rowsAt(1) + (bigRows.length ? 48 : 0) + (note ? noteSize0 * 1.5 * lineCount(note) + 24 : 0);
  const k = Math.min(1, 700 / Math.max(1, naturalH));
  const s1 = s1raw * k, s2 = s2raw * k, ns = noteSize0 * k;
  const noteLines = note ? wrapText(note, Math.max(6, (noteW - 8) / ns)) : [];
  const rowsH = rowsAt(k);
  const strokeBlock = bigRows.length ? 48 * k : 0;
  const noteBlock = note ? 24 * k + noteLines.length * ns * 1.5 : 0;
  const h = rowsH + strokeBlock + noteBlock;
  const cy = clamp(finite(e.y, ending ? 460 : 468), 100 + h / 2, 900 - h / 2);
  const top = cy - h / 2;

  const lastDelay = rows.length ? rows[rows.length - 1].delay : 0.1;
  const strokeP = eio(prog(dt, lastDelay + 0.34, 0.5));
  const noteP = eout(prog(dt, lastDelay + 0.44, 0.46));
  const strokeW = ending
    ? clamp(units(l2) * s2 * 0.62, 200, 380)
    : clamp(Math.max(...bigRows.map((r) => units(r.s + (r.tail ?? '')) * s2 * 0.5), 260), 220, 420);
  const gid = `ghb_${Math.round(finite(e.t, 0) * 1000)}_${ending ? 'end' : 'title'}`;

  return (
    <AbsoluteFill style={{width: 1920, height: 1080, pointerEvents: 'none'}}>
      <div style={{position: 'absolute', left, top, width: w, height: h, textAlign: align}}>
        {rows.map((r, i) => {
          const size = r.small ? s1 : s2;
          const p = eout(prog(dt, r.delay, r.small ? 0.42 : 0.56));
          const color = r.small ? '#f7e7c2' : r.accent ? '#ffd9a8' : '#fcf7ea';
          const ls = ending ? clamp(size * 0.065, 6, 16) : r.small ? clamp(size * 0.16, 6, 22) : clamp(size * 0.02, 2, 6);
          return (
            <div key={i} style={{fontFamily: SERIF, fontWeight: r.small ? 700 : 800, fontSize: size, lineHeight: 1.16,
              letterSpacing: ls, color, whiteSpace: 'pre-wrap', overflowWrap: 'anywhere', textAlign: align,
              marginTop: i ? 8 * k : 0, opacity: p, transform: `translateY(${lerp(26, 0, p)}px)`,
              filter: p < 1 ? `blur(${((1 - p) * 5).toFixed(2)}px)` : undefined,
              textShadow: r.small ? '0 2px 14px rgba(18,42,50,.35)' : '0 5px 26px rgba(18,42,50,.42), 0 1px 3px rgba(18,42,50,.22)'}}>
              {r.s}{r.tail && <span style={{color: '#ffd3a4'}}>{r.tail}</span>}
            </div>
          );
        })}
        {bigRows.length > 0 && <div style={{marginTop: 16 * k, width: strokeW, marginLeft: align === 'center' ? 'auto' : 0, marginRight: align === 'center' ? 'auto' : 0,
          opacity: eout(prog(dt, lastDelay + 0.26, 0.3))}}>
          <Brush w={strokeW} h={26 * k} p={strokeP} id={gid} />
        </div>}
        {note && <div style={{marginTop: 24 * k, maxWidth: noteW, marginLeft: align === 'center' ? 'auto' : 0, marginRight: align === 'center' ? 'auto' : 0,
          fontFamily: SANS, fontWeight: 500, fontSize: ns, lineHeight: 1.5, letterSpacing: 2, color: 'rgba(251,246,231,.86)',
          whiteSpace: 'pre-wrap', overflowWrap: 'anywhere', textAlign: align, textShadow: '0 2px 12px rgba(18,42,50,.35)',
          opacity: noteP, transform: `translateY(${lerp(14, 0, noteP)}px)`}}>
          {noteLines.map((line, i) => <div key={i}>{line || '\u00a0'}</div>)}
        </div>}
      </div>
    </AbsoluteFill>
  );
};

export const Title: React.FC<any> = ({e, t}) => <Heading e={e ?? {}} t={t} />;
export const End: React.FC<any> = ({e, t}) => <Heading e={e ?? {}} t={t} ending />;

const cloudRnd = rnd(4271);
const CLOUDS = Array.from({length: 5}, (_, i) => ({
  x: -140 + cloudRnd() * 1820, y: 46 + cloudRnd() * 250,
  w: 260 + cloudRnd() * 330, h: 44 + cloudRnd() * 50,
  o: 0.26 + cloudRnd() * 0.22, ph: cloudRnd() * 6,
}));

// Material-only fallback world, used when a project disables the photographic plates.
export const Backdrop: React.FC<any> = ({bg, t, lt, cam: _cam}) => {
  const paper = bg?.type === 'paper';
  const framed = bg?.type === 'title' || bg?.type === 'end';
  const local = Math.max(0, finite(lt, finite(t, 0) - finite(bg?.t, 0)));
  const now = finite(t, 0);
  const p = paper ? 1 : eout(prog(local, 0, 0.8));
  if (paper) return (
    <AbsoluteFill style={{width: 1920, height: 1080, overflow: 'hidden', backgroundColor: C.paper, pointerEvents: 'none'}}>
      <div style={{position: 'absolute', inset: 0, backgroundImage:
        'radial-gradient(ellipse at 8% 6%, rgba(156,202,214,.42), transparent 46%), radial-gradient(ellipse at 94% 4%, rgba(233,189,114,.40), transparent 44%), radial-gradient(ellipse at 96% 96%, rgba(127,160,124,.36), transparent 46%), radial-gradient(ellipse at 4% 96%, rgba(221,154,134,.30), transparent 44%)'}} />
      <Img src={staticFile('tex/fiber.jpg')} style={{position: 'absolute', inset: 0, width: '100%', height: '100%', objectFit: 'cover', opacity: 0.5, mixBlendMode: 'multiply'}} />
      <AbsoluteFill style={{boxShadow: 'inset 0 0 120px rgba(96,84,52,.10)'}} />
    </AbsoluteFill>
  );
  return (
    <AbsoluteFill style={{width: 1920, height: 1080, overflow: 'hidden', backgroundColor: '#1f3f4d', pointerEvents: 'none'}}>
      <AbsoluteFill style={{background: 'linear-gradient(180deg,#25485c 0%,#3c6d7d 46%,#e2ad7d 78%,#f3d7a2 100%)'}} />
      <AbsoluteFill style={{background: 'radial-gradient(ellipse at 22% 16%, rgba(120,178,196,.55), transparent 58%), radial-gradient(ellipse at 80% 22%, rgba(155,203,214,.42), transparent 55%)'}} />
      <div style={{position: 'absolute', inset: 0, background: 'radial-gradient(ellipse at 50% 78%, rgba(246,214,160,.80), rgba(240,184,130,.34) 34%, transparent 62%)'}} />
      {framed && <div style={{position: 'absolute', left: 1348, top: 330, width: 178, height: 178, borderRadius: '50%',
        background: 'radial-gradient(circle, #fff3d2 0 30%, #f6d59b 52%, rgba(246,213,155,.25) 70%, transparent 76%)', filter: 'blur(1px)', opacity: p}} />}
      {CLOUDS.map((cl, i) => (
        <div key={i} style={{position: 'absolute', left: cl.x + Math.sin(now * 0.08 + cl.ph) * 26, top: cl.y, width: cl.w, height: cl.h,
          borderRadius: 100, background: `rgba(255,250,240,${cl.o})`, filter: 'blur(14px)', opacity: p,
          boxShadow: i % 2 ? '90px 26px 0 -14px rgba(255,250,240,.34)' : '-70px 22px 0 -18px rgba(255,250,240,.30)'}} />
      ))}
      <svg width={1920} height={1080} viewBox="0 0 1920 1080" style={{position: 'absolute', inset: 0, opacity: p}} aria-hidden="true">
        <path d="M0 910 C150 850 300 855 450 900 C560 860 700 835 860 900 C1010 875 1140 830 1280 900 C1440 860 1620 850 1920 905 L1920 1080 L0 1080 Z" fill="rgba(47,88,78,.86)" style={{filter: 'blur(2px)'}} />
        <path d="M0 980 C220 940 420 952 620 990 C850 950 1100 935 1340 985 C1550 955 1760 950 1920 975 L1920 1080 L0 1080 Z" fill="rgba(34,66,62,.92)" style={{filter: 'blur(1.5px)'}} />
      </svg>
      <Img src={staticFile('tex/fiber.jpg')} style={{position: 'absolute', inset: 0, width: '100%', height: '100%', objectFit: 'cover', opacity: 0.6, mixBlendMode: 'soft-light'}} />
      <AbsoluteFill style={{boxShadow: 'inset 0 0 130px rgba(18,40,48,.34)', opacity: p}} />
    </AbsoluteFill>
  );
};
