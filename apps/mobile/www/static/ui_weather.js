/**
 * 16x16 pixel-art weather canvas renderer extracted from app.js (zero CDN, zero deps).
 */
(() => {
  const WX_PAL = {
    ".": null, "Y": "#fbbf24", "O": "#f59e0b", "W": "#f8fafc", "L": "#cbd5e1",
    "G": "#94a3b8", "D": "#64748b", "B": "#38bdf8", "C": "#e0f2fe", "Z": "#fde047",
  };
  const WX_SPRITES = {
    sunny: [
      ".......Y........", "..Y....Y....Y...", "...Y..YYY..Y....", ".....YYYYY......",
      "....YOOOOOY.....", ".YY.YOOOOOY.YY..", "....YOOOOOY.....", ".....YYYYY......",
      "...Y..YYY..Y....", "..Y....Y....Y...", ".......Y........", "................",
    ],
    partly_cloudy: [
      "....Y...Y.......", "..Y.YYYYY.Y.....", "...YOOOOOY......", "....YOOOOWWW....",
      "...WWWWWWWWWW...", "..WWWWWWWWWWWW..", ".WWLLLLLLLLLLWW.", ".WWWWWWWWWWWWWW.",
      "..LLLLLLLLLLLL..", "................", "................", "................",
    ],
    cloudy: [
      "................", ".....WWWWW......", "...WWWWWWWWW....", "..WWWWWWWWWWWW..",
      ".WWLLLLLLLLLLWW.", "WWWWWWWWWWWWWWWW", "WWLLLLLLLLLLLLWW", ".LLLLLLLLLLLLLL.",
      "................", "................", "................", "................",
    ],
    overcast: [
      "................", "....GGGGGGG.....", "..GGGGGGGGGGG...", ".GGGGDDDDDGGGG..",
      "GGGGGGGGGGGGGGGG", "GGDDDDDDDDDDDDGG", "DDDDDDDDDDDDDDDD", ".DDDDDDDDDDDDDD.",
      "................", "................", "................", "................",
    ],
    fog: [
      "....GGGGGGG.....", "..GGGGGGGGGGG...", ".GGGGDDDDDGGGG..", "..LLLLLLLLLLLL..",
      "................", ".LLLLLLLLLLLLLL.", "................", "..DDDDDDDDDDDD..",
      "................", "...LLLLLLLLLL...", "................", "................",
    ],
    rain: [
      ".....GGGGG......", "...GGGGGGGGG....", "..GGDDDDDDDGG...", ".GGGGGGGGGGGGG..",
      ".DDDDDDDDDDDDD..", "................", "...B...B...B....", "..B...B...B.....",
      "....B...B...B...", "...B...B...B....", "................", "................",
    ],
    snow: [
      ".....GGGGG......", "...GGGGGGGGG....", "..GGLLLLLLLGG...", ".GGGGGGGGGGGGG..",
      ".LLLLLLLLLLLLL..", "................", "..C....C....C...", "....C....C......",
      "..C...C....C....", "....C...C...C...", "................", "................",
    ],
    storm: [
      ".....DDDDD......", "...DDDDDDDDD....", "..DDGGGGGGGDD...", ".DDDDDDDDDDDDD..",
      "......ZZZ.......", ".....ZZZ........", "....ZZZZZ.......", "......ZZ...B....",
      ".....Z....B.....", "....B....B......", "................", "................",
    ],
  };

  window.renderPixelWeather = (canvas, iconState) => {
    const grid = WX_SPRITES[iconState] || WX_SPRITES.sunny;
    const ctx = canvas.getContext("2d");
    canvas.width = grid[0].length;
    canvas.height = grid.length;
    ctx.clearRect(0, 0, canvas.width, canvas.height);
    for (let y = 0; y < grid.length; y += 1) {
      for (let x = 0; x < grid[y].length; x += 1) {
        const col = WX_PAL[grid[y][x]];
        if (!col) continue;
        ctx.fillStyle = col;
        ctx.fillRect(x, y, 1, 1);
      }
    }
  };
})();
