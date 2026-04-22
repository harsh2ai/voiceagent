// Ambient background orb. Exposes window.setOrbState(state) where state is one
// of: 'idle' | 'listen' | 'think' | 'speak'. App.js drives transitions based on
// the agent's server-side status frames.
(function () {
    const canvas = document.getElementById('orb');
    const ctx = canvas.getContext('2d');
    const DPR = window.devicePixelRatio || 1;
    let W = 0, H = 0, CX = 0, CY = 0;

    function resize() {
        W = window.innerWidth;
        H = window.innerHeight;
        canvas.width = W * DPR;
        canvas.height = H * DPR;
        canvas.style.width = W + 'px';
        canvas.style.height = H + 'px';
        ctx.setTransform(DPR, 0, 0, DPR, 0, 0);
        CX = W / 2;
        CY = H / 2;
    }

    let state = 'idle';
    const STATES = {
        idle:   { colors: ['#6366f1', '#8b5cf6', '#a78bfa'], pulseRate: 0.8, pulseAmp: 0.06, rippleRate: 2.2 },
        listen: { colors: ['#06b6d4', '#3b82f6', '#8b5cf6'], pulseRate: 2.0, pulseAmp: 0.18, rippleRate: 0.9 },
        think:  { colors: ['#a78bfa', '#ec4899', '#f59e0b'], pulseRate: 1.4, pulseAmp: 0.10, rippleRate: 1.6 },
        speak:  { colors: ['#f472b6', '#fb923c', '#facc15'], pulseRate: 3.0, pulseAmp: 0.22, rippleRate: 0.5 }
    };

    window.setOrbState = function (s) {
        if (STATES[s]) state = s;
    };

    const ripples = [];
    let lastRippleTime = 0;

    const particles = [];
    for (let i = 0; i < 80; i++) {
        particles.push({
            angle: Math.random() * Math.PI * 2,
            radius: 120 + Math.random() * 400,
            speed: 0.0004 + Math.random() * 0.0018,
            size: 0.5 + Math.random() * 1.6,
            phase: Math.random() * Math.PI * 2
        });
    }

    const BARS = 120;
    const barEnergies = new Array(BARS).fill(0);

    function lerp(a, b, t) { return a + (b - a) * t; }

    function hexToRgba(hex, alpha) {
        const h = hex.replace('#', '');
        const r = parseInt(h.substr(0, 2), 16);
        const g = parseInt(h.substr(2, 2), 16);
        const b = parseInt(h.substr(4, 2), 16);
        return `rgba(${r}, ${g}, ${b}, ${alpha})`;
    }

    let t = 0;

    function draw() {
        t += 0.016;
        const cfg = STATES[state];

        // Soft motion-trail clear
        ctx.fillStyle = 'rgba(8, 6, 20, 0.25)';
        ctx.fillRect(0, 0, W, H);

        const baseR = Math.min(W, H) * 0.14;

        // Drifting particles
        particles.forEach(p => {
            p.angle += p.speed;
            const x = CX + Math.cos(p.angle) * p.radius;
            const y = CY + Math.sin(p.angle) * p.radius;
            const twinkle = 0.3 + 0.5 * Math.abs(Math.sin(t * 1.5 + p.phase));
            ctx.beginPath();
            ctx.arc(x, y, p.size, 0, Math.PI * 2);
            ctx.fillStyle = `rgba(255,255,255,${twinkle * 0.35})`;
            ctx.fill();
        });

        // Ripples
        if (t - lastRippleTime > cfg.rippleRate) {
            ripples.push({ t: 0, strength: 1, colorIdx: Math.floor(Math.random() * 3) });
            lastRippleTime = t;
        }

        for (let i = ripples.length - 1; i >= 0; i--) {
            const rp = ripples[i];
            rp.t += 0.008;
            if (rp.t > 1.4) { ripples.splice(i, 1); continue; }

            const progress = rp.t / 1.4;
            const radius = baseR + progress * Math.min(W, H) * 0.55;
            const alpha = (1 - progress) * 0.5 * rp.strength;
            const color = cfg.colors[rp.colorIdx % cfg.colors.length];

            ctx.beginPath();
            ctx.arc(CX, CY, radius, 0, Math.PI * 2);
            ctx.strokeStyle = hexToRgba(color, alpha * 0.15);
            ctx.lineWidth = 14;
            ctx.stroke();

            ctx.beginPath();
            ctx.arc(CX, CY, radius, 0, Math.PI * 2);
            ctx.strokeStyle = hexToRgba(color, alpha * 0.65);
            ctx.lineWidth = 1.5;
            ctx.stroke();
        }

        // Frequency-bar halo
        for (let i = 0; i < BARS; i++) {
            const base = 0.15;
            let target;
            if (state === 'listen') {
                target = base + Math.abs(Math.sin(t * 4 + i * 0.3)) * 0.4 + Math.random() * 0.12;
            } else if (state === 'speak') {
                target = base + Math.abs(Math.sin(t * 6 + i * 0.5)) * 0.7 + Math.abs(Math.sin(t * 9 + i * 0.8)) * 0.3;
            } else if (state === 'think') {
                target = base + Math.abs(Math.sin(t * 2 + i * 0.2 + Math.sin(t * 0.7) * 2)) * 0.3;
            } else {
                target = base + Math.abs(Math.sin(t * 1.2 + i * 0.15)) * 0.15;
            }
            barEnergies[i] = lerp(barEnergies[i], target, 0.15);
        }

        const barBaseR = baseR * 1.25;
        const barMaxLen = baseR * 0.8;
        for (let i = 0; i < BARS; i++) {
            const angle = (i / BARS) * Math.PI * 2;
            const len = barEnergies[i] * barMaxLen;
            const x1 = CX + Math.cos(angle) * barBaseR;
            const y1 = CY + Math.sin(angle) * barBaseR;
            const x2 = CX + Math.cos(angle) * (barBaseR + len);
            const y2 = CY + Math.sin(angle) * (barBaseR + len);
            const colorIdx = Math.floor((i / BARS) * cfg.colors.length);
            const color = cfg.colors[colorIdx % cfg.colors.length];
            ctx.beginPath();
            ctx.moveTo(x1, y1);
            ctx.lineTo(x2, y2);
            ctx.strokeStyle = hexToRgba(color, 0.45 + barEnergies[i] * 0.45);
            ctx.lineWidth = 1.5;
            ctx.lineCap = 'round';
            ctx.stroke();
        }

        // Orb
        const breath = 1 + Math.sin(t * cfg.pulseRate) * cfg.pulseAmp;
        const orbR = baseR * breath;

        for (let i = 4; i >= 0; i--) {
            const grad = ctx.createRadialGradient(CX, CY, orbR * 0.3, CX, CY, orbR * (1.6 + i * 0.4));
            grad.addColorStop(0, hexToRgba(cfg.colors[0], 0.22));
            grad.addColorStop(0.5, hexToRgba(cfg.colors[1], 0.1));
            grad.addColorStop(1, hexToRgba(cfg.colors[2], 0));
            ctx.fillStyle = grad;
            ctx.beginPath();
            ctx.arc(CX, CY, orbR * (1.6 + i * 0.4), 0, Math.PI * 2);
            ctx.fill();
        }

        const sphereGrad = ctx.createRadialGradient(
            CX - orbR * 0.25, CY - orbR * 0.25, 0,
            CX, CY, orbR
        );
        sphereGrad.addColorStop(0, hexToRgba(cfg.colors[0], 1));
        sphereGrad.addColorStop(0.5, hexToRgba(cfg.colors[1], 0.9));
        sphereGrad.addColorStop(1, hexToRgba(cfg.colors[2], 0.7));
        ctx.beginPath();
        ctx.arc(CX, CY, orbR, 0, Math.PI * 2);
        ctx.fillStyle = sphereGrad;
        ctx.fill();

        ctx.save();
        ctx.beginPath();
        ctx.arc(CX, CY, orbR - 2, 0, Math.PI * 2);
        ctx.clip();
        for (let i = 0; i < 3; i++) {
            const rotAngle = t * (0.4 + i * 0.3) * (i % 2 === 0 ? 1 : -1);
            const offsetX = Math.cos(rotAngle) * orbR * 0.35;
            const offsetY = Math.sin(rotAngle) * orbR * 0.35;
            const blobGrad = ctx.createRadialGradient(
                CX + offsetX, CY + offsetY, 0,
                CX + offsetX, CY + offsetY, orbR * 0.7
            );
            blobGrad.addColorStop(0, hexToRgba(cfg.colors[i % cfg.colors.length], 0.6));
            blobGrad.addColorStop(1, hexToRgba(cfg.colors[i % cfg.colors.length], 0));
            ctx.fillStyle = blobGrad;
            ctx.beginPath();
            ctx.arc(CX + offsetX, CY + offsetY, orbR * 0.7, 0, Math.PI * 2);
            ctx.fill();
        }
        ctx.restore();

        const highlightGrad = ctx.createRadialGradient(
            CX - orbR * 0.35, CY - orbR * 0.4, 0,
            CX - orbR * 0.35, CY - orbR * 0.4, orbR * 0.5
        );
        highlightGrad.addColorStop(0, 'rgba(255,255,255,0.5)');
        highlightGrad.addColorStop(1, 'rgba(255,255,255,0)');
        ctx.fillStyle = highlightGrad;
        ctx.beginPath();
        ctx.arc(CX, CY, orbR, 0, Math.PI * 2);
        ctx.fill();

        ctx.beginPath();
        ctx.arc(CX, CY, orbR - 0.5, 0, Math.PI * 2);
        ctx.strokeStyle = 'rgba(255,255,255,0.3)';
        ctx.lineWidth = 1;
        ctx.stroke();

        requestAnimationFrame(draw);
    }

    resize();
    window.addEventListener('resize', resize);
    requestAnimationFrame(draw);
})();
