(() => {
  const NATIVE_W = 1344;
  const NATIVE_H = 756;

  // 默认回退图（随后由 /api/manifest 动态覆盖为全部 10 状态 × 22 动作）
  const FALLBACK_ROOMS = {
    experiment: "/assets/anime/rooms/room_experiment.jpg",
    coding: "/assets/anime/rooms/room_experiment.jpg",
    gadget: "/assets/anime/rooms/room_experiment.jpg",
    dr_pepper: "/assets/anime/rooms/room_snack.jpg",
    cup_noodle: "/assets/anime/rooms/room_snack.jpg",
    reading: "/assets/anime/rooms/room_reading.jpg",
    phone: "/assets/anime/rooms/room_reading.jpg",
    tidying: "/assets/anime/rooms/room_experiment.jpg",
    window: "/assets/anime/rooms/room_reading.jpg",
    resting: "/assets/anime/rooms/room_reading.jpg",
  };

  const ACTIVITY_LABELS = {
    experiment: "🔬 实验室 · 核心实验",
    coding: "💻 实验室 · 论文与演算",
    gadget: "⚡ 实验室 · 未来道具调试",
    dr_pepper: "🥤 实验室 · 喝胡椒博士",
    cup_noodle: "🍜 实验室 · 吃杯面/宵夜",
    reading: "📖 实验室 · 沙发研读",
    phone: "📱 实验室 · 偷偷刷 @channel",
    tidying: "🧹 实验室 · 整理书架与论文",
    window: "🪟 实验室 · 窗边眺望秋叶原",
    resting: "💤 实验室 · 犯困与小憩",
  };

  const STATE_LABELS = {
    listening: "正在倾听…",
    thinking: "思考中…",
    speaking: "对话中",
    working: "操控电脑中…",
  };

  // 不同状态下细微不同的房间取景偏好（待 15:02 新图到位后各自切换独立实景）
  const POSE_FRAMING = {
    experiment: { zx: 1.0,  ox: 0,   oy: 0 },
    coding:     { zx: 1.08, ox: -55, oy: 12 },
    gadget:     { zx: 1.10, ox: 120, oy: 20 },
    dr_pepper:  { zx: 1.0,  ox: 0,   oy: 0 },
    cup_noodle: { zx: 1.09, ox: -45, oy: -25 },
    reading:    { zx: 1.0,  ox: 0,   oy: 0 },
    phone:      { zx: 1.12, ox: -100, oy: 18 },
    tidying:    { zx: 1.07, ox: 80,  oy: 32 },
    window:     { zx: 1.10, ox: -115, oy: 28 },
    resting:    { zx: 1.05, ox: -85, oy: 8 },
  };

  const THOUGHTS = {
    experiment: ["嗯…这组海马体突触数据还是有点偏差…", "示波器波形稳定了，再记录一组样本。"],
    coding:     ["这个矩阵推导好像漏了一个负号……", "再写两页论文就把结论发出去。"],
    gadget:     ["电话微波炉的放电间隔还是太不稳定了…", "这根杜邦线到底谁接反的？"],
    dr_pepper:  ["果然搞科研还是得配一罐冰镇 Dr Pepper。", "这才是知性人士的饮料。"],
    cup_noodle: ["杯面三分钟刚好，趁热吃吧。", "……才不是不会用筷子，只是面太滑了！"],
    reading:    ["这篇记忆重塑论文的论证挺严密的。", "窗外阳光正好，难得这么安静。"],
    phone:      ["@channel 上那帮家伙今天又在瞎吵什么…", "咳、才不是在偷看帖子，是在收集舆情！"],
    tidying:    ["谁又把实验报告塞到最上面那层了…", "桌面终于稍微能看一点了。"],
    window:     ["今天秋叶原的天空还挺透亮的。", "你现在在忙什么呢……"],
    resting:    ["……有点困了，稍微闭眼休息五分钟…", "zzZ… 才不是偷懒，是突触整理时间…"],
  };

  // 由 face_grid_classic.png / face_grid_labcoat.png 实测像素校准
  const FACE_RIGS = {
    classic: {
      pivotX: 676, pivotY: 305,
      neckBandTop: 255, neckBandBot: 365,
      leftEye:  { x: 645, y: 211, rx: 25, ry: 16, tilt: 0.04 },
      rightEye: { x: 733, y: 219, rx: 22, ry: 15, tilt: -0.05 },
      leftBrow:  { x: 642, y: 186, w: 46, baseAngle: 0.03 },
      rightBrow: { x: 732, y: 194, w: 42, baseAngle: -0.04 },
      mouth:     { x: 682, y: 278, w: 24 },
      leftCheek: { x: 633, y: 242, rx: 26, ry: 11 },
      rightCheek:{ x: 730, y: 247, rx: 22, ry: 10 },
      skin: "#f1d9c2",
      hair: "#6e3021",
      lash: "#261a18",
      fgUrl: "/assets/anime/classic/fg.png",
      fallbackUrl: "/assets/anime/classic/neutral_closed.jpg",
    },
    labcoat: {
      pivotX: 666, pivotY: 274,
      neckBandTop: 224, neckBandBot: 332,
      leftEye:  { x: 643, y: 183, rx: 24, ry: 15, tilt: 0.05 },
      rightEye: { x: 721, y: 193, rx: 21, ry: 15, tilt: -0.05 },
      leftBrow:  { x: 640, y: 158, w: 44, baseAngle: 0.03 },
      rightBrow: { x: 721, y: 168, w: 40, baseAngle: -0.04 },
      mouth:     { x: 670, y: 243, w: 22 },
      leftCheek: { x: 630, y: 215, rx: 24, ry: 11 },
      rightCheek:{ x: 717, y: 220, rx: 21, ry: 10 },
      skin: "#eed3bd",
      hair: "#6e3021",
      lash: "#261a18",
      fgUrl: "/assets/anime/labcoat/fg.png",
      fallbackUrl: "/assets/anime/labcoat/neutral_closed.jpg",
    },
  };

  // 5 种日语元音赛璐璐口型目标比例（宽扁自然，绝无圆圈贴纸感）
  const VISEME_PROFILES = {
    closed: { w: 0,  h: 0,    arch: 0.0,  teeth: 0.0 },
    i:      { w: 26, h: 4.4,  arch: -0.6, teeth: 0.95 },
    e:      { w: 24, h: 7.0,  arch: -0.4, teeth: 0.72 },
    a:      { w: 23, h: 10.2, arch: -0.8, teeth: 0.62 },
    u:      { w: 14, h: 4.2,  arch: 0.3,  teeth: 0.0 },
    o:      { w: 15, h: 7.4,  arch: 0.4,  teeth: 0.12 },
  };

  // ---- 运行状态 ----
  let manifest = null;
  let curState = "idle";
  let curActivity = "experiment";
  let curPose = "exp_typing";
  let outfitMode = "auto";
  let activityMode = "auto";
  let curEmotion = "neutral";
  let curOutfit = "labcoat";
  let curViseme = "closed";
  let targetLip = 0.0;
  let smoothLip = 0.0;
  let gazeX = 0.0, gazeY = 0.0;
  let smoothGazeX = 0.0, smoothGazeY = 0.0;
  let forcedPeriod = null;
  let returnIdleTimer = null;
  let subHideTimer = null;
  let thoughtHideTimer = null;

  // 2.5D 大幅度骨骼与物理变量
  let curBodyX = 0, curBodyY = 0, curBodyTilt = 0;
  let curHeadX = 0, curHeadY = 0, curHeadTilt = 0;
  let curScale = 1.0;
  let hairPos = 0, hairVel = 0;
  let prevHeadTilt = 0;
  let impulse = { kind: "", startMs: -1, dur: 650 };
  let blushAmt = 0.0;
  let mw = 0, mh = 0, mTeeth = 0, mArch = 0;
  let nextBlinkAt = performance.now() + 2600;
  let blinkStartAt = -1;
  const BLINK_DUR = 145;

  // DOM 引用
  const roomMover = document.getElementById("room-mover");
  const portraitLayer = document.getElementById("portrait-layer");
  const portraitBgMover = document.getElementById("portrait-bg-mover");
  const portraitFgMover = document.getElementById("portrait-fg-mover");
  const roomImgA = document.getElementById("room-img-a");
  const roomImgB = document.getElementById("room-img-b");
  const roomVidA = document.getElementById("room-vid-a");
  const roomVidB = document.getElementById("room-vid-b");
  const roomFxCanvas = document.getElementById("room-fx-canvas");
  const rCtx = roomFxCanvas.getContext("2d");
  const rigCanvas = document.getElementById("rig-canvas");
  const faceCanvas = document.getElementById("face-canvas");
  const fCtx = faceCanvas.getContext("2d");
  const todOverlay = document.getElementById("tod-overlay");
  const statusDot = document.getElementById("status-dot");
  const statusText = document.getElementById("status-text");
  const poseSub = document.getElementById("pose-sub");
  const hudClock = document.getElementById("hud-clock");
  const subWrap = document.getElementById("subtitle-wrap");
  const subZh = document.getElementById("sub-zh");
  const subJa = document.getElementById("sub-ja");
  const waveBars = Array.from(document.querySelectorAll("#waveform span"));
  const thoughtBubble = document.getElementById("thought-bubble");
  const thoughtText = document.getElementById("thought-text");
  const alertPop = document.getElementById("alert-pop");

  // ---- WebGL 2.5D 分区网格骨骼渲染器 (24×32 可变形三角网格) ----
  const COLS = 24, ROWS = 32;
  const gl = rigCanvas.getContext("webgl", { alpha: true, premultipliedAlpha: false, antialias: true });
  let glProg = null, posBuf = null, uvBuf = null, idxBuf = null, idxCount = 0;
  let uTexLoc = null;
  const rigTextures = { classic: null, labcoat: null };
  const rigLoaded = { classic: false, labcoat: false };
  const basePos = new Float32Array((COLS + 1) * (ROWS + 1) * 2);
  const dynPos = new Float32Array((COLS + 1) * (ROWS + 1) * 2);
  const uvs = new Float32Array((COLS + 1) * (ROWS + 1) * 2);

  function initWebGLRig() {
    if (!gl) return;
    const vsSrc = `
      attribute vec2 a_pos;
      attribute vec2 a_uv;
      varying vec2 v_uv;
      void main() {
        gl_Position = vec4(a_pos, 0.0, 1.0);
        v_uv = a_uv;
      }
    `;
    const fsSrc = `
      precision mediump float;
      uniform sampler2D u_tex;
      varying vec2 v_uv;
      void main() {
        gl_FragColor = texture2D(u_tex, v_uv);
      }
    `;
    const compile = (type, src) => {
      const s = gl.createShader(type);
      gl.shaderSource(s, src);
      gl.compileShader(s);
      return s;
    };
    glProg = gl.createProgram();
    gl.attachShader(glProg, compile(gl.VERTEX_SHADER, vsSrc));
    gl.attachShader(glProg, compile(gl.FRAGMENT_SHADER, fsSrc));
    gl.linkProgram(glProg);
    gl.useProgram(glProg);

    const indices = [];
    for (let r = 0; r <= ROWS; r++) {
      const v = r / ROWS;
      for (let c = 0; c <= COLS; c++) {
        const u = c / COLS;
        const i = (r * (COLS + 1) + c) * 2;
        basePos[i] = u * NATIVE_W;
        basePos[i + 1] = v * NATIVE_H;
        uvs[i] = u;
        uvs[i + 1] = v;
      }
    }
    for (let r = 0; r < ROWS; r++) {
      for (let c = 0; c < COLS; c++) {
        const a = r * (COLS + 1) + c;
        const b = a + 1;
        const d = a + (COLS + 1);
        const e = d + 1;
        indices.push(a, b, d, b, e, d);
      }
    }
    idxCount = indices.length;

    posBuf = gl.createBuffer();
    gl.bindBuffer(gl.ARRAY_BUFFER, posBuf);
    gl.bufferData(gl.ARRAY_BUFFER, dynPos, gl.DYNAMIC_DRAW);
    const aPos = gl.getAttribLocation(glProg, "a_pos");
    gl.enableVertexAttribArray(aPos);
    gl.vertexAttribPointer(aPos, 2, gl.FLOAT, false, 0, 0);

    uvBuf = gl.createBuffer();
    gl.bindBuffer(gl.ARRAY_BUFFER, uvBuf);
    gl.bufferData(gl.ARRAY_BUFFER, uvs, gl.STATIC_DRAW);
    const aUv = gl.getAttribLocation(glProg, "a_uv");
    gl.enableVertexAttribArray(aUv);
    gl.vertexAttribPointer(aUv, 2, gl.FLOAT, false, 0, 0);

    idxBuf = gl.createBuffer();
    gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, idxBuf);
    gl.bufferData(gl.ELEMENT_ARRAY_BUFFER, new Uint16Array(indices), gl.STATIC_DRAW);

    uTexLoc = gl.getUniformLocation(glProg, "u_tex");
    gl.enable(gl.BLEND);
    gl.blendFunc(gl.SRC_ALPHA, gl.ONE_MINUS_SRC_ALPHA);

    for (const key of ["classic", "labcoat"]) {
      const img = new Image();
      img.onload = () => {
        const tex = gl.createTexture();
        gl.bindTexture(gl.TEXTURE_2D, tex);
        gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
        gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
        gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR);
        gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
        gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, img);
        rigTextures[key] = tex;
        rigLoaded[key] = true;
      };
      img.src = FACE_RIGS[key].fgUrl;
    }
  }

  function smoothstep(edge0, edge1, x) {
    const t = Math.max(0, Math.min(1, (x - edge0) / Math.max(1e-5, edge1 - edge0)));
    return t * t * (3 - 2 * t);
  }

  function renderWebGLRig(rig, tSec, breatheChest, hairOffset) {
    if (!gl || !rigLoaded[curOutfit]) return;
    gl.viewport(0, 0, NATIVE_W, NATIVE_H);
    gl.clearColor(0, 0, 0, 0);
    gl.clear(gl.COLOR_BUFFER_BIT);

    const cx = rig.pivotX;
    const cy = rig.pivotY;
    const cosB = Math.cos(curBodyTilt), sinB = Math.sin(curBodyTilt);
    const cosH = Math.cos(curBodyTilt + curHeadTilt), sinH = Math.sin(curBodyTilt + curHeadTilt);
    const bodyPivotY = NATIVE_H + 40;

    for (let i = 0; i < basePos.length; i += 2) {
      const bx = basePos[i];
      const by = basePos[i + 1];

      // 1) 身体基底呼吸与重心摆动（底边锚定稳固，上半身大幅度呼吸摆动）
      const bodyW = 1.0 - smoothstep(320, NATIVE_H, by) * 0.85;
      const dx0 = bx - cx;
      const dy0 = by - bodyPivotY;
      // 胸部柔和扩张呼吸
      const chestFactor = Math.exp(-Math.pow((by - 470) / 145, 2));
      const sx = 1.0 + breatheChest * 0.022 * chestFactor;
      const sy = 1.0 + breatheChest * 0.012;
      let tx = cx + dx0 * sx * cosB - dy0 * sy * sinB + curBodyX * bodyW;
      let ty = bodyPivotY + dx0 * sx * sinB + dy0 * sy * cosB + curBodyY * bodyW;

      // 2) 颈部以上独立大角度歪头/点头/追随（平滑过渡带，零撕裂）
      const headW = 1.0 - smoothstep(rig.neckBandTop, rig.neckBandBot, by);
      if (headW > 0.001) {
        const hdx = bx - cx;
        const hdy = by - cy;
        const hx = cx + hdx * cosH - hdy * sinH + curBodyX + curHeadX;
        const hy = cy + hdx * sinH + hdy * cosH + curBodyY + curHeadY;
        tx = tx * (1 - headW) + hx * headW;
        ty = ty * (1 - headW) + hy * headW;
      }

      // 3) Live2D 风格发梢与红领带物理惯性摆动
      const distX = Math.abs(bx - cx);
      const isOuterHair = distX > 90 && by > 160 && by < 640;
      const isLowerTie = distX < 62 && by > 390 && by < 690;
      if (isOuterHair) {
        const hw = smoothstep(90, 175, distX) * smoothstep(160, 420, by);
        tx += hairOffset * hw * (1.0 + 0.3 * Math.sin(tSec * 2.4 + by * 0.015));
      } else if (isLowerTie) {
        const tw = smoothstep(390, 620, by);
        tx += hairOffset * 0.58 * tw;
      }

      // 4) 转换到 WebGL NDC [-1, 1]（保持与 1344x756 face-canvas 100% 同步）
      dynPos[i] = (tx / NATIVE_W) * 2.0 - 1.0;
      dynPos[i + 1] = 1.0 - (ty / NATIVE_H) * 2.0;
    }

    gl.useProgram(glProg);
    gl.activeTexture(gl.TEXTURE0);
    gl.bindTexture(gl.TEXTURE_2D, rigTextures[curOutfit]);
    gl.uniform1i(uTexLoc, 0);
    gl.bindBuffer(gl.ARRAY_BUFFER, posBuf);
    gl.bufferSubData(gl.ARRAY_BUFFER, 0, dynPos);
    gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, idxBuf);
    gl.drawElements(gl.TRIANGLES, idxCount, gl.UNSIGNED_SHORT, 0);
  }

  // ---- 房间切换与 /api/manifest（优先硬件解码循环 MP4，无视频自动回退静态 JPG） ----
  let roomFrontIsA = true;
  let roomVidFrontIsA = true;
  let activeRoomSrc = "";
  let activeRoomIsVideo = false;
  let activeVidEl = null;

  function resolveRoomUrl(act, poseId) {
    if (manifest && manifest.states && manifest.states[act]) {
      const st = manifest.states[act];
      const pObj = st.poses.find((p) => p.id === poseId) || st.poses[0];
      if (pObj) {
        return {
          url: pObj.exists ? pObj.file_url : st.fallback_url,
          videoUrl: pObj.has_video ? pObj.video_url : "",
          hasVideo: !!pObj.has_video,
          label: pObj.label || "",
          stLabel: st.label || "",
        };
      }
      return { url: st.fallback_url, videoUrl: "", hasVideo: false, label: "", stLabel: st.label || "" };
    }
    return { url: FALLBACK_ROOMS[act] || FALLBACK_ROOMS.experiment, videoUrl: "", hasVideo: false, label: "", stLabel: ACTIVITY_LABELS[act] || "" };
  }

  function syncRoomVideoPlayback() {
    if (!activeRoomIsVideo || !activeVidEl) return;
    if (curState === "idle") {
      activeVidEl.play().catch(() => {});
    } else {
      try { activeVidEl.pause(); } catch (_e) {}
    }
  }

  function setRoomScene(act, poseId) {
    const info = resolveRoomUrl(act, poseId);
    const targetSrc = info.hasVideo ? info.videoUrl : info.url;
    if (targetSrc !== activeRoomSrc) {
      activeRoomSrc = targetSrc;
      if (info.hasVideo) {
        activeRoomIsVideo = true;
        const incomingV = roomVidFrontIsA ? roomVidB : roomVidA;
        const outgoingV = roomVidFrontIsA ? roomVidA : roomVidB;
        incomingV.muted = true;
        incomingV.loop = true;
        incomingV.playsInline = true;
        incomingV.src = info.videoUrl;
        incomingV.load();
        const activate = () => {
          if (activeRoomSrc !== info.videoUrl) return;
          incomingV.classList.add("active");
          outgoingV.classList.remove("active");
          roomImgA.classList.remove("active");
          roomImgB.classList.remove("active");
          activeVidEl = incomingV;
          if (curState === "idle") incomingV.play().catch(() => {});
          setTimeout(() => {
            if (!outgoingV.classList.contains("active")) {
              try { outgoingV.pause(); } catch (_e) {}
            }
          }, 950);
        };
        incomingV.addEventListener("loadeddata", activate, { once: true });
        incomingV.addEventListener("canplay", activate, { once: true });
        if (incomingV.readyState >= 2) activate();
        roomVidFrontIsA = !roomVidFrontIsA;
      } else {
        activeRoomIsVideo = false;
        activeVidEl = null;
        roomVidA.classList.remove("active");
        roomVidB.classList.remove("active");
        try { roomVidA.pause(); roomVidB.pause(); } catch (_e) {}
        const incoming = roomFrontIsA ? roomImgB : roomImgA;
        const outgoing = roomFrontIsA ? roomImgA : roomImgB;
        incoming.src = info.url;
        incoming.classList.add("active");
        outgoing.classList.remove("active");
        roomFrontIsA = !roomFrontIsA;
      }
    } else {
      syncRoomVideoPlayback();
    }
    poseSub.textContent = info.label || "";
    thoughtBubble.classList.toggle("pos-right", act === "reading" || act === "resting" || act === "phone" || act === "window");
  }

  async function loadManifest() {
    try {
      const r = await fetch("/api/manifest");
      manifest = await r.json();
      setRoomScene(curActivity, curPose);
      updateHudLabel();
    } catch (_e) {}
  }

  function resolveOutfit() {
    if (outfitMode === "classic" || outfitMode === "labcoat") return outfitMode;
    return (curActivity === "experiment" || curActivity === "coding" || curActivity === "gadget") ? "labcoat" : "classic";
  }

  function syncPortraitOutfit() {
    curOutfit = resolveOutfit();
  }

  function triggerMotion(kind) {
    if (!kind) return;
    impulse = { kind: String(kind).toLowerCase(), startMs: performance.now(), dur: kind === "shake" ? 680 : 620 };
  }

  function updateHudLabel() {
    if (curState === "idle") {
      statusDot.className = "dot idle";
      const info = resolveRoomUrl(curActivity, curPose);
      statusText.textContent = info.stLabel || ACTIVITY_LABELS[curActivity] || "实验室待机中";
      poseSub.textContent = info.label || "";
      poseSub.style.display = info.label ? "block" : "none";
    } else {
      const cls = ["listening", "thinking", "speaking"].includes(curState) ? curState : "thinking";
      statusDot.className = `dot ${cls}`;
      statusText.textContent = STATE_LABELS[curState] || curState;
      poseSub.style.display = "none";
    }
  }

  function updateTimeOfDay() {
    const now = new Date();
    hudClock.textContent = `${String(now.getHours()).padStart(2, "0")}:${String(now.getMinutes()).padStart(2, "0")}`;
    let period = forcedPeriod;
    if (!period) {
      const h = now.getHours();
      if (h >= 6 && h < 11) period = "morning";
      else if (h >= 11 && h < 17) period = "afternoon";
      else if (h >= 17 && h < 20) period = "dusk";
      else period = "night";
    }
    todOverlay.className = curActivity === "resting" && curState === "idle" ? "night" : period;
  }

  function showThought(text, durationMs = 5500) {
    if (!text || curState !== "idle") return;
    thoughtText.textContent = text;
    thoughtBubble.classList.remove("hidden");
    if (thoughtHideTimer) clearTimeout(thoughtHideTimer);
    thoughtHideTimer = setTimeout(() => thoughtBubble.classList.add("hidden"), durationMs);
  }

  function flashAlert() {
    alertPop.classList.remove("hidden");
    setTimeout(() => alertPop.classList.add("hidden"), 420);
  }

  function applyState(st, act, pose) {
    if (act) {
      curActivity = act;
      if (pose) curPose = pose;
      setRoomScene(curActivity, curPose);
      syncPortraitOutfit();
      updateTimeOfDay();
    } else if (pose) {
      curPose = pose;
      setRoomScene(curActivity, curPose);
    }
    if (!st) {
      updateHudLabel();
      return;
    }
    const prev = curState;
    curState = st;
    if (returnIdleTimer) { clearTimeout(returnIdleTimer); returnIdleTimer = null; }

    if (st === "idle") {
      if (subHideTimer) clearTimeout(subHideTimer);
      subHideTimer = setTimeout(() => { if (curState === "idle") subWrap.classList.add("hidden"); }, 2200);
      if (prev !== "idle") {
        returnIdleTimer = setTimeout(() => {
          if (curState === "idle") {
            portraitLayer.classList.remove("active");
            syncRoomVideoPlayback();
          }
        }, 2200);
      } else {
        portraitLayer.classList.remove("active");
        syncRoomVideoPlayback();
      }
    } else {
      thoughtBubble.classList.add("hidden");
      syncPortraitOutfit();
      if (prev === "speaking" && st === "listening") {
        if (subHideTimer) clearTimeout(subHideTimer);
        subHideTimer = setTimeout(() => { if (curState !== "speaking") subWrap.classList.add("hidden"); }, 3500);
      }
      if (prev === "idle") {
        flashAlert();
        triggerMotion("nod");
        setTimeout(() => { if (curState !== "idle") { portraitLayer.classList.add("active"); syncRoomVideoPlayback(); } }, 120);
      } else {
        if (st === "thinking" && prev !== "thinking") triggerMotion("tilt");
        portraitLayer.classList.add("active");
        syncRoomVideoPlayback();
      }
    }
    updateHudLabel();
  }

  function applyEmotion(em) {
    const prev = curEmotion;
    curEmotion = em || "neutral";
    if (prev !== curEmotion && curState !== "idle") {
      if (curEmotion === "tsundere") triggerMotion("shake");
      else if (curEmotion === "surprised") triggerMotion("surprised");
      else if (curEmotion === "happy") triggerMotion("bounce");
      else if (curEmotion === "shy" || curEmotion === "serious") triggerMotion("tilt");
    }
  }

  function applySubtitle(zh, ja, show) {
    if (subHideTimer) { clearTimeout(subHideTimer); subHideTimer = null; }
    if (!show || (!zh && !ja)) { subWrap.classList.add("hidden"); return; }
    subZh.textContent = zh || "";
    subJa.textContent = ja || "";
    subJa.style.display = ja ? "block" : "none";
    subWrap.classList.remove("hidden");
  }

  // ---- 房间环境粒子、示波器脉冲、杯面热气、小憩 zZz ----
  const motes = Array.from({ length: 36 }, () => ({
    x: Math.random() * NATIVE_W, y: Math.random() * NATIVE_H,
    r: 1.0 + Math.random() * 2.1, vx: (Math.random() - 0.5) * 0.16,
    vy: -0.07 - Math.random() * 0.18, a: 0.14 + Math.random() * 0.36,
    ph: Math.random() * Math.PI * 2,
  }));
  const steamWisps = Array.from({ length: 8 }, (_, i) => ({ phase: i * 0.8, xOff: (Math.random() - 0.5) * 26 }));
  const zzzItems = Array.from({ length: 3 }, (_, i) => ({ phase: i * 1.15 }));

  function drawRoomFx(nowMs) {
    rCtx.clearRect(0, 0, NATIVE_W, NATIVE_H);
    const t = nowMs * 0.001;
    for (const m of motes) {
      m.x += m.vx + Math.sin(t * 0.7 + m.ph) * 0.07;
      m.y += m.vy;
      if (m.y < -10) { m.y = NATIVE_H + 10; m.x = Math.random() * NATIVE_W; }
      if (m.x < -10) m.x = NATIVE_W + 10;
      if (m.x > NATIVE_W + 10) m.x = -10;
      const alpha = m.a * (0.65 + 0.35 * Math.sin(t * 1.9 + m.ph));
      rCtx.beginPath();
      rCtx.arc(m.x, m.y, m.r, 0, Math.PI * 2);
      rCtx.fillStyle = `rgba(253, 224, 142, ${alpha.toFixed(3)})`;
      rCtx.fill();
    }
    // 示波器绿色波形
    rCtx.save();
    rCtx.beginPath();
    for (let i = 0; i <= 24; i++) {
      const px = 930 + (i / 24) * 46;
      const py = 474 + Math.sin(t * 4.2 + i * 0.65) * 8.6;
      if (i === 0) rCtx.moveTo(px, py); else rCtx.lineTo(px, py);
    }
    rCtx.strokeStyle = `rgba(134, 255, 168, ${(0.28 + 0.16 * Math.sin(t * 3.1)).toFixed(3)})`;
    rCtx.lineWidth = 1.6;
    rCtx.stroke();
    rCtx.restore();

    if (curActivity === "dr_pepper" || curActivity === "cup_noodle") {
      rCtx.save();
      for (const s of steamWisps) {
        const life = (t * 0.45 + s.phase) % 1.0;
        const sx = 780 + s.xOff + Math.sin(life * 5.0 + s.phase) * 9;
        const sy = 486 - life * 76;
        const alpha = Math.sin(life * Math.PI) * 0.36;
        rCtx.beginPath();
        rCtx.arc(sx, sy, 6 + life * 16, 0, Math.PI * 2);
        rCtx.fillStyle = `rgba(255, 250, 240, ${alpha.toFixed(3)})`;
        rCtx.fill();
      }
      rCtx.restore();
    }
    if (curActivity === "resting") {
      rCtx.save();
      rCtx.font = "bold 20px 'Microsoft YaHei UI', sans-serif";
      for (const z of zzzItems) {
        const life = (t * 0.38 + z.phase) % 1.0;
        const zx = 1135 + Math.sin(life * 3.2) * 14 + life * 18;
        const zy = 248 - life * 78;
        const alpha = Math.sin(life * Math.PI) * 0.78;
        rCtx.fillStyle = `rgba(252, 211, 77, ${alpha.toFixed(3)})`;
        rCtx.fillText(life > 0.5 ? "Z" : "z", zx, zy);
      }
      rCtx.restore();
    }
  }

  // ---- 面部绘制（与 WebGL 头部顶点共享完全一致的旋转/平移矩阵！） ----
  function drawEyelid(ctx, eye, blinkAmt, rig, happySmile) {
    if (happySmile) {
      ctx.save();
      ctx.translate(eye.x, eye.y);
      ctx.rotate(eye.tilt || 0);
      // 柔和羽化遮盖眼睛主体（保留自然眼眶周遭肤色与眉毛）
      const eg = ctx.createRadialGradient(0, 1, 6, 0, 1, eye.rx + 5);
      eg.addColorStop(0.0, rig.skin);
      eg.addColorStop(0.72, rig.skin);
      eg.addColorStop(1.0, "rgba(238, 211, 189, 0)");
      ctx.fillStyle = eg;
      ctx.beginPath();
      ctx.ellipse(0, 1, eye.rx + 5, eye.ry + 3, 0, 0, Math.PI * 2);
      ctx.fill();
      ctx.beginPath();
      ctx.moveTo(-eye.rx * 0.78, 3);
      ctx.quadraticCurveTo(0, -eye.ry * 0.68, eye.rx * 0.78, 3);
      ctx.strokeStyle = rig.lash;
      ctx.lineWidth = 2.6;
      ctx.lineCap = "round";
      ctx.stroke();
      ctx.restore();
      return;
    }
    if (blinkAmt <= 0.02) return;
    ctx.save();
    ctx.translate(eye.x, eye.y);
    ctx.rotate(eye.tilt || 0);
    const topY = -eye.ry - 3;
    const h = (eye.ry * 2 + 6) * blinkAmt;
    ctx.beginPath();
    ctx.ellipse(0, 0, eye.rx + 4, eye.ry + 4, 0, 0, Math.PI * 2);
    ctx.clip();
    ctx.fillStyle = rig.skin;
    ctx.fillRect(-eye.rx - 5, topY, (eye.rx + 5) * 2, h);
    if (blinkAmt > 0.35) {
      const lashY = topY + h - 3;
      const curve = 4 + blinkAmt * 4;
      ctx.beginPath();
      ctx.moveTo(-eye.rx + 2, lashY - 2);
      ctx.quadraticCurveTo(0, lashY + curve, eye.rx - 2, lashY - 2);
      ctx.strokeStyle = rig.lash;
      ctx.lineWidth = 3.2;
      ctx.lineCap = "round";
      ctx.stroke();
    }
    ctx.restore();
  }

  function drawDynamicBrows(ctx, rig, emotion) {
    if (emotion !== "tsundere" && emotion !== "shy" && emotion !== "surprised" && emotion !== "serious") return;
    ctx.save();
    const angleDelta =
      emotion === "tsundere" ? 0.16 :
      emotion === "serious" ? 0.11 :
      emotion === "shy" ? -0.15 : 0.0;
    const yDelta =
      emotion === "surprised" ? -7.5 :
      emotion === "tsundere" ? 3.5 :
      emotion === "serious" ? 2.5 : -1.0;

    for (const [b, side] of [[rig.leftBrow, 1], [rig.rightBrow, -1]]) {
      ctx.save();
      ctx.translate(b.x, b.y);
      // 柔和遮住原眉
      const fg = ctx.createRadialGradient(0, 0, 2, 0, 0, b.w * 0.6);
      fg.addColorStop(0.0, rig.skin);
      fg.addColorStop(0.65, rig.skin);
      fg.addColorStop(1.0, "rgba(241, 217, 194, 0)");
      ctx.fillStyle = fg;
      ctx.beginPath();
      ctx.ellipse(0, 0, b.w * 0.56, 7.5, 0, 0, Math.PI * 2);
      ctx.fill();

      ctx.translate(0, yDelta);
      ctx.rotate(b.baseAngle + angleDelta * side);
      ctx.beginPath();
      ctx.moveTo(-b.w * 0.46, 0);
      ctx.quadraticCurveTo(0, emotion === "surprised" ? -4.5 : -1.5, b.w * 0.46, 0);
      ctx.strokeStyle = rig.hair;
      ctx.lineWidth = 2.4;
      ctx.lineCap = "round";
      ctx.stroke();
      ctx.restore();
    }
    ctx.restore();
  }

  function drawCheekBlush(ctx, rig, amt) {
    if (amt <= 0.03) return;
    ctx.save();
    for (const c of [rig.leftCheek, rig.rightCheek]) {
      const g = ctx.createRadialGradient(c.x, c.y, 1, c.x, c.y, c.rx * 1.15);
      g.addColorStop(0, `rgba(244, 114, 134, ${(amt * 0.48).toFixed(3)})`);
      g.addColorStop(1, "rgba(244, 114, 134, 0)");
      ctx.fillStyle = g;
      ctx.beginPath();
      ctx.ellipse(c.x, c.y, c.rx * 1.15, c.ry * 1.25, 0, 0, Math.PI * 2);
      ctx.fill();
      if (amt > 0.45) {
        const lineA = Math.min(0.62, (amt - 0.35) * 0.9);
        ctx.strokeStyle = `rgba(225, 92, 112, ${lineA.toFixed(3)})`;
        ctx.lineWidth = 1.4;
        ctx.lineCap = "round";
        for (let k = -1; k <= 1; k++) {
          const lx = c.x + k * 7;
          ctx.beginPath();
          ctx.moveTo(lx + 2, c.y - 4);
          ctx.lineTo(lx - 2, c.y + 4);
          ctx.stroke();
        }
      }
    }
    ctx.restore();
  }

  function drawAnimeMouth(ctx, rig, lipVal, viseme, emotion) {
    const active = lipVal >= 0.08 && viseme !== "closed";
    const prof = active ? (VISEME_PROFILES[viseme] || VISEME_PROFILES.a) : VISEME_PROFILES.closed;
    const scaleAmp = active ? (0.58 + 0.48 * Math.min(1.0, lipVal)) : 0.0;
    const tgtW = prof.w * (active ? (0.86 + 0.18 * Math.min(1.0, lipVal)) : 0.0);
    const tgtH = prof.h * scaleAmp;
    const tgtTeeth = active ? prof.teeth : 0.0;
    const tgtArch = active ? (emotion === "happy" ? prof.arch - 0.9 : prof.arch) : 0.0;

    mw += (tgtW - mw) * (active ? 0.50 : 0.45);
    mh += (tgtH - mh) * (active ? 0.52 : 0.48);
    mTeeth += (tgtTeeth - mTeeth) * 0.45;
    mArch += (tgtArch - mArch) * 0.45;

    if (mw < 3.0 || mh < 1.2) return;
    const m = rig.mouth;
    const hw = mw * 0.5;
    const topY = -mh * 0.28;
    const botY = mh * 0.72;
    const isHappy = emotion === "happy";

    ctx.save();
    ctx.translate(m.x, m.y);
    const fg = ctx.createRadialGradient(0, 0, 4, 0, 0, Math.max(m.w * 0.95, hw + 11));
    fg.addColorStop(0.0, rig.skin);
    fg.addColorStop(0.62, rig.skin);
    fg.addColorStop(1.0, "rgba(241, 217, 194, 0)");
    ctx.fillStyle = fg;
    ctx.beginPath();
    ctx.ellipse(0, 0.5, Math.max(m.w * 0.92, hw + 10), Math.max(7.5, mh * 0.68 + 3.5), 0, 0, Math.PI * 2);
    ctx.fill();

    ctx.beginPath();
    const cornerDrop = isHappy ? -1.4 : 0.6;
    ctx.moveTo(-hw, topY + cornerDrop);
    ctx.quadraticCurveTo(0, topY + mArch * 1.4, hw, topY + cornerDrop);
    ctx.quadraticCurveTo(hw * 0.88, botY, hw * 0.28, botY);
    ctx.lineTo(-hw * 0.28, botY);
    ctx.quadraticCurveTo(-hw * 0.88, botY, -hw, topY + cornerDrop);
    ctx.closePath();

    ctx.fillStyle = "#a34d55";
    ctx.fill();

    ctx.save();
    ctx.clip();
    if (mh > 5.0) {
      ctx.fillStyle = "#df8d91";
      ctx.beginPath();
      ctx.ellipse(0, botY + 1.4, hw * 0.72, mh * 0.48, 0, 0, Math.PI * 2);
      ctx.fill();
    }
    if (mTeeth > 0.15 && mh > 2.4) {
      ctx.fillStyle = `rgba(255, 251, 247, ${(0.92 * Math.min(1, mTeeth)).toFixed(3)})`;
      ctx.fillRect(-hw * 0.92, topY - 2.2, mw * 0.92, Math.min(mh * 0.48, 3.6));
    }
    ctx.restore();

    ctx.beginPath();
    ctx.moveTo(-hw - 1.4, topY + cornerDrop + 0.5);
    ctx.quadraticCurveTo(0, topY + mArch * 1.4, hw + 1.4, topY + cornerDrop + 0.5);
    ctx.strokeStyle = "#3b2622";
    ctx.lineWidth = 1.65;
    ctx.lineCap = "round";
    ctx.stroke();

    ctx.beginPath();
    ctx.moveTo(-hw * 0.34, botY);
    ctx.lineTo(hw * 0.34, botY);
    ctx.strokeStyle = "rgba(68, 42, 38, 0.48)";
    ctx.lineWidth = 0.85;
    ctx.stroke();

    if (mh > 4.2) {
      ctx.beginPath();
      ctx.moveTo(-4.0, botY + 4.2);
      ctx.quadraticCurveTo(0, botY + 5.0, 4.0, botY + 4.2);
      ctx.strokeStyle = "rgba(182, 134, 114, 0.42)";
      ctx.lineWidth = 1.05;
      ctx.stroke();
    }
    ctx.restore();
  }

  function drawFaceFrame(rig, nowMs) {
    fCtx.clearRect(0, 0, NATIVE_W, NATIVE_H);
    if (!portraitLayer.classList.contains("active")) return;

    let blinkAmt = 0.0;
    if (blinkStartAt < 0 && nowMs >= nextBlinkAt) blinkStartAt = nowMs;
    if (blinkStartAt >= 0) {
      const p = (nowMs - blinkStartAt) / BLINK_DUR;
      if (p >= 1.0) { blinkStartAt = -1; nextBlinkAt = nowMs + 2800 + Math.random() * 2600; }
      else blinkAmt = Math.sin(p * Math.PI);
    }

    const tgtBlush = curEmotion === "shy" ? 0.88 : curEmotion === "tsundere" ? 0.46 : curEmotion === "happy" ? 0.28 : 0.0;
    blushAmt += (tgtBlush - blushAmt) * 0.08;

    fCtx.save();
    // 与 WebGL 头部完全一致的变换矩阵：歪头 ±10° 时五官 100% 锁定！
    fCtx.translate(rig.pivotX + curBodyX + curHeadX, rig.pivotY + curBodyY + curHeadY);
    fCtx.rotate(curBodyTilt + curHeadTilt);
    fCtx.translate(-rig.pivotX, -rig.pivotY);

    drawCheekBlush(fCtx, rig, blushAmt);
    drawDynamicBrows(fCtx, rig, curEmotion);
    drawAnimeMouth(fCtx, rig, smoothLip, curViseme, curEmotion);
    const happyEyes = curEmotion === "happy" && curState === "speaking" && smoothLip > 0.25;
    drawEyelid(fCtx, rig.leftEye, blinkAmt, rig, happyEyes);
    drawEyelid(fCtx, rig.rightEye, blinkAmt, rig, happyEyes);
    fCtx.restore();
  }

  // ---- THA3 实时神经网络骨骼帧接收器（自动适配 512 / 1024 超分直绘，跳过二次降采样） ----
  let tha3LiveActive = false;
  let lastTha3FrameMs = 0;
  let tha3Dim = 0;
  let tha3ImgData = null;
  const rig2dCanvas = document.createElement("canvas");
  rig2dCanvas.width = 512;
  rig2dCanvas.height = 512;
  rig2dCanvas.id = "tha3-canvas";
  rig2dCanvas.style.cssText = [
    "position:absolute",
    "left:50%",
    "bottom:-3.2%",
    "height:103.2%",
    "width:auto",
    "aspect-ratio:1/1",
    "transform:translateX(-50%)",
    "pointer-events:none",
    "display:none",
    "image-rendering:auto",
  ].join(";");
  portraitFgMover.insertBefore(rig2dCanvas, faceCanvas);
  const tha3Ctx = rig2dCanvas.getContext("2d");

  function renderTha3Frame(arrayBuf) {
    if (!arrayBuf || (arrayBuf.byteLength % 4) !== 0) return;
    const pixels = arrayBuf.byteLength / 4;
    const dim = Math.round(Math.sqrt(pixels));
    if (dim * dim !== pixels || (dim !== 512 && dim !== 1024)) return;
    if (tha3Dim !== dim || !tha3ImgData) {
      tha3Dim = dim;
      rig2dCanvas.width = dim;
      rig2dCanvas.height = dim;
      tha3ImgData = tha3Ctx.createImageData(dim, dim);
    }
    tha3ImgData.data.set(new Uint8ClampedArray(arrayBuf));
    tha3Ctx.putImageData(tha3ImgData, 0, 0);
    if (!tha3LiveActive) {
      tha3LiveActive = true;
      rigCanvas.style.display = "none";
      rig2dCanvas.style.display = "block";
    }
    lastTha3FrameMs = performance.now();
  }

  // ---- 统一 60fps 主循环 ----
  let lastNow = performance.now();
  function tick(nowMs) {
    const dt = Math.min(0.05, Math.max(0.004, (nowMs - lastNow) / 1000.0));
    lastNow = nowMs;
    const t = nowMs * 0.001;
    const vw = window.innerWidth;
    const vh = window.innerHeight;
    const baseCover = Math.max(vw / NATIVE_W, vh / NATIVE_H) * 1.05;

    smoothGazeX += (gazeX - smoothGazeX) * 0.09;
    smoothGazeY += (gazeY - smoothGazeY) * 0.09;
    smoothLip += (targetLip - smoothLip) * (targetLip > smoothLip ? 0.56 : 0.30);

    // 1) 计算大幅度骨骼目标姿态
    const breatheChest = Math.sin(t * 1.65);
    let tgtBodyX = smoothGazeX * 14 + Math.sin(t * 0.58) * 10;
    let tgtBodyY = breatheChest * 5.2 - (curState === "speaking" ? smoothLip * 5.5 : 0);
    let tgtBodyTilt = (smoothGazeX * 0.022) + Math.sin(t * 0.48) * 0.018;

    let tgtHeadX = smoothGazeX * 18 + Math.sin(t * 0.72) * 5;
    let tgtHeadY = smoothGazeY * 11 + Math.cos(t * 1.35) * 3.0 + (curState === "speaking" ? -smoothLip * 2.5 : 0);
    let tgtHeadTilt = smoothGazeX * 0.075 + Math.sin(t * 0.62) * 0.036;
    let tgtScale = (curState === "speaking" || curState === "listening") ? 1.065 : (curState === "thinking" ? 1.03 : 1.0);

    if (curState === "thinking") { tgtHeadTilt += 0.125; tgtHeadY -= 4; }
    else if (curEmotion === "shy") { tgtHeadTilt -= 0.095; tgtHeadY += 5; }
    else if (curEmotion === "happy") { tgtHeadTilt += 0.075; tgtBodyY -= 4; }
    else if (curEmotion === "tsundere") { tgtHeadTilt -= 0.065; }

    // 一次性动作脉冲 (nod / shake / tilt / bounce / surprised)
    if (impulse.startMs >= 0) {
      const p = (nowMs - impulse.startMs) / impulse.dur;
      if (p >= 1.0) { impulse.startMs = -1; }
      else {
        const env = Math.sin(p * Math.PI);
        if (impulse.kind === "nod") {
          tgtHeadY += Math.sin(p * Math.PI * 2) * 14 * env;
        } else if (impulse.kind === "shake") {
          tgtHeadTilt += Math.sin(p * Math.PI * 4) * 0.135 * env;
          tgtHeadX += Math.sin(p * Math.PI * 4) * 12 * env;
        } else if (impulse.kind === "tilt") {
          tgtHeadTilt += 0.13 * env;
        } else if (impulse.kind === "bounce") {
          tgtBodyY -= Math.abs(Math.sin(p * Math.PI * 2)) * 13 * env;
          tgtScale += 0.025 * env;
        } else if (impulse.kind === "surprised") {
          tgtBodyY -= 14 * env;
          tgtScale += 0.035 * env;
        }
      }
    }

    // 弹性平滑插值
    const kMove = 0.14;
    curBodyX += (tgtBodyX - curBodyX) * kMove;
    curBodyY += (tgtBodyY - curBodyY) * kMove;
    curBodyTilt += (tgtBodyTilt - curBodyTilt) * kMove;
    curHeadX += (tgtHeadX - curHeadX) * 0.16;
    curHeadY += (tgtHeadY - curHeadY) * 0.16;
    curHeadTilt += (tgtHeadTilt - curHeadTilt) * 0.16;
    curScale += (tgtScale - curScale) * 0.06;

    // 2) 发丝/红领带弹簧阻尼物理惯性
    const headAngVel = (curHeadTilt - prevHeadTilt) / dt;
    prevHeadTilt = curHeadTilt;
    const hairTarget = -curHeadTilt * 44 - curBodyX * 0.28 - headAngVel * 5.2;
    const springF = (hairTarget - hairPos) * 48.0;
    hairVel = (hairVel + springF * dt) * Math.exp(-7.5 * dt);
    hairPos += hairVel * dt;

    // 3) 房间层与 2.5D 近景背景/前景独立深度视差
    const fr = POSE_FRAMING[curActivity] || { zx: 1.0, ox: 0, oy: 0 };
    const rpx = -smoothGazeX * 10 + fr.ox;
    const rpy = -smoothGazeY * 6 + fr.oy + Math.sin(t * 1.1) * 1.8;
    roomMover.style.transform = `translate(-50%, -50%) translate(${rpx.toFixed(2)}px, ${rpy.toFixed(2)}px) scale(${(baseCover * fr.zx * (1 + Math.sin(t * 0.72) * 0.006)).toFixed(4)})`;

    const bgPx = -smoothGazeX * 7;
    const bgPy = -smoothGazeY * 4;
    portraitBgMover.style.transform = `translate(-50%, -50%) translate(${bgPx.toFixed(2)}px, ${bgPy.toFixed(2)}px) scale(${(baseCover * 1.03).toFixed(4)})`;
    portraitFgMover.style.transform = `translate(-50%, -50%) translate(${(-smoothGazeX * 16).toFixed(2)}px, ${(-smoothGazeY * 8).toFixed(2)}px) scale(${(baseCover * curScale).toFixed(4)})`;

    drawRoomFx(nowMs);
    if (portraitLayer.classList.contains("active")) {
      const rig = FACE_RIGS[curOutfit] || FACE_RIGS.classic;
      // 超过 2.5s 没收到 THA3 二进制帧时自动回退旧版前端骨骼
      if (tha3LiveActive && (nowMs - lastTha3FrameMs > 2500)) {
        tha3LiveActive = false;
        rig2dCanvas.style.display = "none";
        rigCanvas.style.display = "block";
      }
      if (tha3LiveActive) {
        // THA3 已接管：清空旧版手绘嘴唇/眉毛/眼皮，仅保留非常轻柔的羞涩腮红氛围
        fCtx.clearRect(0, 0, NATIVE_W, NATIVE_H);
        const tgtBlush = curEmotion === "shy" ? 0.55 : curEmotion === "tsundere" ? 0.28 : 0.0;
        blushAmt += (tgtBlush - blushAmt) * 0.08;
        if (blushAmt > 0.02) {
          fCtx.save();
          fCtx.translate(NATIVE_W * 0.5, 224);
          const lg = fCtx.createRadialGradient(-44, 0, 2, -44, 0, 34);
          lg.addColorStop(0, `rgba(244, 114, 128, ${(blushAmt * 0.36).toFixed(3)})`);
          lg.addColorStop(1, "rgba(244, 114, 128, 0)");
          fCtx.fillStyle = lg;
          fCtx.beginPath(); fCtx.ellipse(-44, 0, 34, 16, 0, 0, Math.PI * 2); fCtx.fill();
          const rg = fCtx.createRadialGradient(44, 0, 2, 44, 0, 34);
          rg.addColorStop(0, `rgba(244, 114, 128, ${(blushAmt * 0.36).toFixed(3)})`);
          rg.addColorStop(1, "rgba(244, 114, 128, 0)");
          fCtx.fillStyle = rg;
          fCtx.beginPath(); fCtx.ellipse(44, 0, 34, 16, 0, 0, Math.PI * 2); fCtx.fill();
          fCtx.restore();
        }
      } else {
        renderWebGLRig(rig, t, breatheChest, hairPos);
        drawFaceFrame(rig, nowMs);
      }
    }

    waveBars.forEach((bar, idx) => {
      const h = 3 + smoothLip * 12 * (0.45 + 0.55 * Math.abs(Math.sin(nowMs * 0.014 + idx * 0.7)));
      bar.style.height = `${Math.round(h)}px`;
    });

    requestAnimationFrame(tick);
  }

  // ---- 闲置碎碎念调度 ----
  setInterval(() => {
    if (curState === "idle") {
      const list = THOUGHTS[curActivity] || THOUGHTS.experiment;
      showThought(list[Math.floor(Math.random() * list.length)], 5800);
    }
  }, 55000);

  // ---- WebSocket 通信 ----
  let retryDelay = 1000;
  function connectWS() {
    const proto = location.protocol === "https:" ? "wss:" : "ws:";
    const ws = new WebSocket(`${proto}//${location.host}/ws`);
    ws.binaryType = "arraybuffer";
    ws.onopen = () => { retryDelay = 1000; };
    ws.onmessage = (ev) => {
      if (ev.data instanceof ArrayBuffer) {
        renderTha3Frame(ev.data);
        return;
      }
      let msg;
      try { msg = JSON.parse(ev.data); } catch (_e) { return; }
      if (msg.type === "snapshot") {
        if (msg.outfit_mode) outfitMode = msg.outfit_mode;
        if (msg.activity_mode) activityMode = msg.activity_mode;
        if (msg.emotion) curEmotion = msg.emotion;
        applyState(msg.state || "idle", msg.activity || "experiment", msg.pose);
        if (msg.subtitle) applySubtitle(msg.subtitle.zh, msg.subtitle.ja, msg.subtitle.show);
      } else if (msg.type === "state") {
        applyState(msg.state, msg.activity, msg.pose);
      } else if (msg.type === "config") {
        if (msg.outfit_mode) outfitMode = msg.outfit_mode;
        if (msg.activity_mode) activityMode = msg.activity_mode;
        if (msg.activity) curActivity = msg.activity;
        if (msg.pose) curPose = msg.pose;
        setRoomScene(curActivity, curPose);
        syncPortraitOutfit();
        updateHudLabel();
        updateTimeOfDay();
      } else if (msg.type === "emotion") {
        applyEmotion(msg.emotion);
      } else if (msg.type === "motion") {
        triggerMotion(msg.motion);
      } else if (msg.type === "subtitle") {
        applySubtitle(msg.zh, msg.ja, msg.show);
      } else if (msg.type === "lip") {
        targetLip = Math.min(1.0, Math.max(0.0, Number(msg.v || 0)));
        if (msg.viseme) curViseme = String(msg.viseme).toLowerCase();
        else if (targetLip < 0.08) curViseme = "closed";
      } else if (msg.type === "gaze") {
        gazeX = Math.max(-1, Math.min(1, Number(msg.x || 0)));
        gazeY = Math.max(-1, Math.min(1, Number(msg.y || 0)));
      } else if (msg.type === "thought") {
        showThought(msg.text || "", 6000);
      } else if (msg.type === "reload_manifest") {
        activeRoomSrc = "";
        loadManifest();
      } else {
        if (msg.outfit_mode) outfitMode = msg.outfit_mode;
        if (msg.activity_mode) activityMode = msg.activity_mode;
        if (msg.emotion) applyEmotion(msg.emotion);
        if (msg.motion) triggerMotion(msg.motion);
        if (msg.activity || msg.state || msg.pose) applyState(msg.state || curState, msg.activity, msg.pose);
        if (msg.subtitle) applySubtitle(msg.subtitle.zh, msg.subtitle.ja, msg.subtitle.show);
        if (typeof msg.lip === "number") targetLip = Math.min(1.0, Math.max(0.0, msg.lip));
        if (msg.viseme) curViseme = String(msg.viseme).toLowerCase();
      }
    };
    ws.onclose = () => { setTimeout(connectWS, retryDelay); retryDelay = Math.min(8000, retryDelay * 1.5); };
  }

  window.addEventListener("pointermove", (e) => {
    gazeX = (e.clientX / Math.max(1, window.innerWidth)) * 2 - 1;
    gazeY = (e.clientY / Math.max(1, window.innerHeight)) * 2 - 1;
  });

  window.addEventListener("keydown", (e) => {
    if (e.key === "1") { forcedPeriod = "morning"; updateTimeOfDay(); }
    else if (e.key === "2") { forcedPeriod = "afternoon"; updateTimeOfDay(); }
    else if (e.key === "3") { forcedPeriod = "dusk"; updateTimeOfDay(); }
    else if (e.key === "4") { forcedPeriod = "night"; updateTimeOfDay(); }
    else if (e.key === "0") { forcedPeriod = null; updateTimeOfDay(); }
    else if (e.code === "Space") { applyState(curState === "idle" ? "speaking" : "idle"); }
  });

  initWebGLRig();
  loadManifest();
  setRoomScene(curActivity, curPose);
  syncPortraitOutfit();
  updateTimeOfDay();
  updateHudLabel();
  setInterval(updateTimeOfDay, 15000);
  connectWS();
  requestAnimationFrame(tick);
})();
