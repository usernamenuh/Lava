import { fullTurn, noise, radialGlow } from "./sceneDrawing";

const craterX = 299;
const craterY = 355;
const peaks = new Path2D(
  "M-900 550 H-130 L19 496 58 508 99 470 145 487 207 464 244 491 292 460 370 492 413 471 465 488 519 463 575 486 637 460 682 471 731 437 794 483 865 470 980 518 H1800 V653 H-900Z",
);
const island = new Path2D(
  "M-232 623 -73 594 8 596 69 564 113 541 160 500 188 465 215 441 247 400 277 351 292 359 314 350 339 390 375 424 406 462 462 500 493 529 541 539 602 573 652 581 746 628 V675 H-232Z",
);
const litSlope = new Path2D(
  "M-232 623 -73 594 8 596 69 564 113 541 160 500 188 465 215 441 247 400 277 351 295 360 271 396 255 438 230 467 206 520 161 538 120 580 44 610Z",
);
const shadowSlope = new Path2D(
  "M314 350 339 390 375 424 406 462 462 500 493 529 541 539 602 573 542 572 483 547 427 535 385 485 360 468 351 423 322 394Z",
);
const rockCuts = new Path2D(
  "M283 369 258 419 229 449 218 488 169 529 145 570 M273 398 259 444 227 499 215 531 178 566 M303 377 313 412 307 448 323 493 312 537 335 566 M325 384 348 424 355 464 386 502 412 520 M340 395 368 430 399 463 415 490 451 517 M226 469 184 505 159 514 124 552 78 572 34 602 M405 488 431 510 466 525 502 550",
);
const lava = new Path2D(
  "M291 358 Q290 377 305 391 Q314 401 294 424 L286 445 Q284 460 268 471 L260 494 232 510 227 527 M286 445 Q286 468 302 481 L309 509 297 531 M295 423 Q318 430 322 449 L340 470 M263 495 262 508 247 525 247 539",
);
const seaLine = new Path2D(
  "M-900 608 H-60 Q20 586 115 604 T287 608 Q390 620 513 578 T732 548 Q850 538 950 575 H1800 V1700 H-900Z",
);
const wave = new Path2D(
  "M209 1700 V847 C284 772 406 726 481 659 C555 593 579 525 558 491 C547 471 524 477 502 502 C483 487 513 439 559 424 C621 404 653 439 692 470 C755 523 823 530 911 514 Q1040 488 1200 532 H1800 V1700Z",
);
const crest = new Path2D(
  "M1800 532 H1200 Q1040 488 911 514 C823 530 755 523 692 470 C653 439 621 404 559 424 C513 439 483 487 502 502 C524 477 547 471 558 491 C553 461 527 467 511 478 C527 449 569 438 601 444 C638 450 656 476 691 501 C765 558 828 561 918 540 Q1060 513 1200 550 H1800Z",
);
const internalCurrent = new Path2D(
  "M247 838 C340 764 438 741 505 680 C585 607 611 522 573 482 C650 508 628 591 568 662 C486 755 358 758 247 838Z M691 526 C748 578 834 587 973 544 C848 614 749 607 691 526Z",
);
const foamBands = new Path2D(
  "M285 786 C376 746 434 724 489 677 M317 798 C432 750 527 702 583 597 C600 565 611 516 578 483 M386 801 C481 757 541 723 585 655 M603 485 C631 517 624 578 597 621 M641 485 C660 506 673 530 701 549 C777 600 874 579 943 561 M740 589 C822 614 895 607 960 580",
);

const ash = Array.from({ length: 35 }, (_, index) => ({
  offset: index / 35,
  drift: (noise(index + 200) - 0.5) * 155,
  lift: 195 + noise(index + 280) * 90,
  radius: 23 + noise(index + 400) * 39,
  tint: index % 3,
}));
const embers = Array.from({ length: 108 }, (_, index) => ({
  offset: noise(index + 500),
  drift: (noise(index + 620) - 0.5) * 320,
  lift: 180 + noise(index + 750) * 760,
  radius: 0.8 + noise(index + 880) * 2.5,
}));
const surfaceRipples = Array.from({ length: 86 }, (_, index) => ({
  x: noise(index + 1000) * 1500 - 350,
  depth: noise(index + 1100),
  length: 12 + noise(index + 1200) * 140,
  offset: noise(index + 1300) * fullTurn,
}));
const spray = Array.from({ length: 94 }, (_, index) => ({
  offset: noise(index + 1400),
  position: noise(index + 1500),
  radius: 0.6 + noise(index + 1600) * 2.6,
  lift: 9 + noise(index + 1700) * 54,
}));
const strata = Array.from({ length: 145 }, (_, index) => ({
  x: noise(index + 1800) * 650,
  y: 365 + noise(index + 2000) * 244,
  size: 4 + noise(index + 2180) * 34,
}));

let smokeSprites: HTMLCanvasElement[] | undefined;

function makeSmokeSprites(owner: Document) {
  return ["#474251", "#776076", "#c8755d"].map((tint) => {
    const stamp = owner.createElement("canvas");
    stamp.width = stamp.height = 144;
    const paint = stamp.getContext("2d")!;
    for (let index = 0; index < 19; index++) {
      const x = 43 + noise(index * 5) * 57;
      const y = 39 + noise(index * 11 + 2) * 54;
      const radius = 12 + noise(index * 7 + 4) * 31;
      radialGlow(paint, x, y, radius, tint + "a7", tint + "00");
    }
    return stamp;
  });
}

function drawAsh(context: CanvasRenderingContext2D, progress: number) {
  const sprites = (smokeSprites ??= makeSmokeSprites(
    context.canvas.ownerDocument,
  ));
  for (const puff of ash) {
    const age = (progress * 2 + puff.offset) % 1;
    const x = craterX + age * age * 234 + puff.drift * age;
    const y = craterY - age * puff.lift;
    const radius = (17 + puff.radius * age) * (1 + age * 1.16);
    const opacity = Math.sin(Math.PI * age);
    context.globalAlpha = 0.78 * opacity;
    context.drawImage(
      sprites[puff.tint],
      x - radius,
      y - radius,
      2 * radius,
      2 * radius,
    );
  }
  context.globalAlpha = 1;
}

function drawVolcano(context: CanvasRenderingContext2D, progress: number) {
  const phase = progress * fullTurn;
  context.fillStyle = "#473b4a";
  context.fill(peaks);

  const rock = context.createLinearGradient(168, 358, 456, 588);
  rock.addColorStop(0, "#af5744");
  rock.addColorStop(0.32, "#56363c");
  rock.addColorStop(0.73, "#27252f");
  rock.addColorStop(1, "#181e28");
  context.fillStyle = rock;
  context.fill(island);
  context.fillStyle = "#ae604b42";
  context.fill(litSlope);
  context.fillStyle = "#080f225b";
  context.fill(shadowSlope);

  context.save();
  context.clip(island);
  context.strokeStyle = "#eaa08347";
  context.lineWidth = 1.35;
  context.stroke(rockCuts);
  context.lineWidth = 0.85;
  for (const stratum of strata) {
    const direction = stratum.x < craterX ? 1 : -1;
    context.beginPath();
    context.moveTo(stratum.x, stratum.y);
    context.lineTo(
      stratum.x + direction * stratum.size,
      stratum.y - stratum.size * 0.76,
    );
    context.strokeStyle = stratum.size < 12 ? "#ffc29940" : "#080e1d65";
    context.stroke();
  }
  radialGlow(context, craterX, craterY + 25, 106, "#ff5a29a5", "#ff5a2900");
  context.restore();

  const heat = (1 + Math.cos(3 * phase)) / 2;
  radialGlow(
    context,
    craterX,
    craterY - 5,
    72 + heat * 18,
    "#ff652aaf",
    "#ff652a00",
  );
  context.strokeStyle = "#ff3d1a37";
  context.lineWidth = 17;
  context.stroke(lava);
  context.strokeStyle = "#fa532b";
  context.lineWidth = 5.6;
  context.stroke(lava);
  context.strokeStyle = "#ff9a48";
  context.lineWidth = 2.8;
  context.stroke(lava);
  context.strokeStyle = "#fff5b3";
  context.lineWidth = 1.5;
  context.setLineDash([10, 18, 3, 15]);
  context.lineDashOffset = -46 * 6 * progress;
  context.stroke(lava);
  context.setLineDash([]);

  for (const ember of embers) {
    const age = (ember.offset + progress * 3) % 1;
    const x = craterX + ember.drift * age + 25 * age * age;
    const y = craterY - ember.lift * age * (1 - age) + 82 * age * age;
    const opacity = Math.sin(Math.PI * age);
    const dx = ember.drift * 0.032;
    const dy = (-ember.lift * (1 - 2 * age) + 164 * age) * 0.018;
    context.globalAlpha = opacity * 0.93;
    context.beginPath();
    context.moveTo(x - dx, y - dy);
    context.lineTo(x, y);
    context.lineWidth = ember.radius;
    context.strokeStyle = ember.radius > 2.4 ? "#ffc779" : "#ff7846";
    context.stroke();
  }
  context.globalAlpha = 1;
}

function drawWater(
  context: CanvasRenderingContext2D,
  progress: number,
  visibleBottom: number,
) {
  const phase = progress * fullTurn;
  const ocean = context.createLinearGradient(
    0,
    548,
    0,
    Math.max(visibleBottom, 756),
  );
  ocean.addColorStop(0, "#354654");
  ocean.addColorStop(0.4, "#173648");
  ocean.addColorStop(1, "#081723");
  context.fillStyle = ocean;
  context.fill(seaLine);

  context.save();
  context.clip(seaLine);
  for (const ripple of surfaceRipples) {
    const x =
      ripple.x + Math.sin(phase + ripple.offset) * (9 + ripple.depth * 17);
    const y = 594 + ripple.depth * (Math.max(visibleBottom, 760) - 574);
    const length = ripple.length * (0.5 + ripple.depth);
    const color =
      x > 105 && x < 379 && ripple.depth < 0.63
        ? "255, 140, 89"
        : "143, 202, 216";
    context.beginPath();
    context.moveTo(x, y);
    context.bezierCurveTo(
      x + length * 0.33,
      y - 4,
      x + length * 0.69,
      y + 8,
      x + length,
      y + 3,
    );
    context.strokeStyle = `rgba(${color}, ${0.1 + ripple.depth * 0.26})`;
    context.lineWidth = 0.75 + 1.25 * ripple.depth;
    context.stroke();
  }
  context.restore();

  // The curl surges forward, then eases back into the next swell.
  context.save();
  const surge = (1 + Math.sin(phase)) / 2;
  context.translate(-33 * surge, 12 * Math.cos(phase));
  context.translate(602, 641);
  context.scale(1 + surge * 0.035, 1 + surge * 0.085);
  context.translate(-602, -641);
  const curl = context.createLinearGradient(619, 428, 746, 849);
  curl.addColorStop(0, "#c4e4db");
  curl.addColorStop(0.19, "#3d8795");
  curl.addColorStop(0.59, "#1a4657");
  curl.addColorStop(1, "#0c2331");
  context.fillStyle = curl;
  context.fill(wave);
  context.fillStyle = "#adcfcf21";
  context.fill(internalCurrent);

  const foam = context.createLinearGradient(490, 449, 828, 531);
  foam.addColorStop(0, "#ffede0");
  foam.addColorStop(0.56, "#dff9f1");
  foam.addColorStop(1, "#83b7c0");
  context.fillStyle = foam;
  context.fill(crest);
  context.strokeStyle = "#a5dad368";
  context.lineWidth = 1.8;
  context.stroke(foamBands);
  context.strokeStyle = "#e1ffed96";
  context.setLineDash([7, 14, 1.5, 19]);
  context.lineDashOffset = -41.5 * 5 * progress;
  context.stroke(foamBands);
  context.setLineDash([]);

  for (const drop of spray) {
    const age = (drop.offset + progress * 3) % 1;
    const fromLip = drop.position;
    const x = 493 + 375 * fromLip - 40 * age * (1 - fromLip);
    const y =
      499 -
      89 * Math.sin(fromLip * Math.PI * 1.32) -
      drop.lift * Math.sin(age * Math.PI) +
      age * 14;
    context.globalAlpha = Math.sin(age * Math.PI) * 0.71;
    context.fillStyle = "#dcf8ed";
    context.beginPath();
    context.ellipse(x, y, drop.radius, drop.radius * 0.69, -0.24, 0, fullTurn);
    context.fill();
  }
  context.restore();
}

export function drawDisasterScene(
  context: CanvasRenderingContext2D,
  width: number,
  height: number,
  progress: number,
) {
  // A single scale preserves the silhouette of the volcano and the wave curl.
  // The sky and sea extend past the composition to accommodate taller screens.
  const scale = Math.min(width / 800, height / 690);
  const breadth = width / scale;
  const depth = height / scale;
  const left = (800 - breadth) / 2;
  const top = (800 - depth) * 0.52;
  context.setTransform(scale, 0, 0, scale, -left * scale, -top * scale);

  const sky = context.createLinearGradient(0, top, 0, 659);
  sky.addColorStop(0, "#181924");
  sky.addColorStop(0.54, "#433045");
  sky.addColorStop(0.85, "#9e584c");
  sky.addColorStop(1, "#543c43");
  context.fillStyle = sky;
  context.fillRect(left, top, breadth, depth);
  radialGlow(context, 270, 369, 334, "#e14d28b4", "#e14d2800");
  radialGlow(context, 708, 352, 290, "#e08e6a38", "#e08e6a00");

  context.lineJoin = context.lineCap = "round";
  drawAsh(context, progress);
  drawVolcano(context, progress);
  drawWater(context, progress, top + depth);

  const vignette = context.createLinearGradient(
    0,
    top + depth * 0.79,
    0,
    top + depth,
  );
  vignette.addColorStop(0, "#090f1b00");
  vignette.addColorStop(1, "#090f1b9e");
  context.fillStyle = vignette;
  context.fillRect(left, top + depth * 0.79, breadth, depth * 0.21);
}
