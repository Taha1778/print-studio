"use client";

import { useEffect, useMemo } from "react";
import * as THREE from "three";

const turn = Math.PI * 2;
const cobalt = "#2449D8";
const apricot = "#FFAB7D";
const cream = "#FFE0C9";

function Plastic({ color }: { color: string }) {
  return (
    <meshPhysicalMaterial
      color={color}
      roughness={0.3}
      clearcoat={0.9}
      clearcoatRoughness={0.16}
    />
  );
}

function useGeometries<T extends THREE.BufferGeometry[]>(create: () => T) {
  const geometries = useMemo(create, [create]);
  useEffect(
    () => () => geometries.forEach((geometry) => geometry.dispose()),
    [geometries],
  );
  return geometries;
}

function vaseGeometry() {
  // The cross section follows the shell from the base, over the rim and down into the cavity.
  const points = [
    [0.0, -1.1, 0],
    [0.32, -1.1, 0],
    [0.44, -1.06, 0.012],
    [0.5, -0.88, 0.024],
    [0.7, -0.7, 0.048],
    [0.8, -0.42, 0.066],
    [0.76, -0.16, 0.066],
    [0.64, 0.09, 0.057],
    [0.46, 0.37, 0.04],
    [0.41, 0.64, 0.023],
    [0.47, 0.88, 0.013],
    [0.55, 1.03, 0.009],
    [0.55, 1.095, 0.006],
    [0.48, 1.1, 0.004],
    [0.44, 1.03, 0.004],
    [0.37, 0.86, 0.006],
    [0.32, 0.64, 0.012],
    [0.37, 0.35, 0.02],
    [0.55, 0.06, 0.027],
    [0.67, -0.27, 0.03],
    [0.65, -0.56, 0.029],
    [0.48, -0.84, 0.014],
    [0.28, -0.92, 0],
    [0.0, -0.92, 0],
  ];
  const profile = new THREE.CatmullRomCurve3(
    points.map(
      ([radius, height, fluting]) => new THREE.Vector3(radius, height, fluting),
    ),
  );
  const shell = profile.getPoints(85);
  const segments = 88;
  const positions: number[] = [];
  const indices: number[] = [];

  for (const [ring, section] of shell.entries()) {
    for (let segment = 0; segment < segments; segment++) {
      const angle = (segment * turn) / segments;
      const fluting = Math.cos(11 * (angle - section.y * 0.35));
      const radius = section.x + section.z * fluting;
      const height = Math.max(-1.1, section.y);
      positions.push(
        radius * Math.cos(angle),
        height,
        radius * Math.sin(angle) * 0.56,
      );

      if (ring < shell.length - 1) {
        const a = ring * segments + segment;
        const b = ring * segments + ((segment + 1) % segments);
        indices.push(a, a + segments, b, b, a + segments, b + segments);
      }
    }
  }

  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute(
    "position",
    new THREE.Float32BufferAttribute(positions, 3),
  );
  geometry.setIndex(indices);
  geometry.computeVertexNormals();
  return [geometry];
}

function Vase() {
  const [body] = useGeometries(vaseGeometry);
  return (
    <mesh geometry={body} castShadow>
      <Plastic color={apricot} />
    </mesh>
  );
}

function extrude(shape: THREE.Shape, depth: number, bevel: number) {
  const geometry = new THREE.ExtrudeGeometry(shape, {
    depth,
    bevelSize: bevel,
    bevelThickness: bevel,
    bevelSegments: 3,
    curveSegments: 14,
    steps: 1,
  });
  geometry.translate(0, 0, -depth / 2);
  return geometry;
}

function keyTagGeometries() {
  const outline = new THREE.Shape();
  outline.moveTo(-0.56, -0.94);
  outline.bezierCurveTo(-0.74, -0.88, -0.82, -0.72, -0.8, -0.54);
  outline.lineTo(-0.72, 0.28);
  outline.bezierCurveTo(-0.7, 0.53, -0.55, 0.81, -0.3, 0.99);
  outline.bezierCurveTo(-0.13, 1.11, 0.13, 1.11, 0.3, 0.99);
  outline.bezierCurveTo(0.55, 0.81, 0.7, 0.53, 0.72, 0.28);
  outline.lineTo(0.8, -0.54);
  outline.bezierCurveTo(0.82, -0.72, 0.74, -0.88, 0.56, -0.94);
  outline.bezierCurveTo(0.33, -1.04, -0.33, -1.04, -0.56, -0.94);
  outline.closePath();
  outline.holes.push(new THREE.Path().absarc(0, 0.62, 0.229, 0, turn, false));

  const stripes = [0, -0.23].map((offset) => {
    const stripe = new THREE.Shape();
    stripe.moveTo(-0.57, offset - 0.26);
    stripe.bezierCurveTo(
      -0.39,
      offset - 0.26,
      -0.23,
      offset - 0.14,
      -0.09,
      offset,
    );
    stripe.bezierCurveTo(
      0.11,
      offset + 0.2,
      0.34,
      offset + 0.26,
      0.51,
      offset + 0.19,
    );
    stripe.bezierCurveTo(
      0.6,
      offset + 0.15,
      0.61,
      offset + 0.05,
      0.52,
      offset + 0.044,
    );
    stripe.bezierCurveTo(
      0.31,
      offset + 0.13,
      0.18,
      offset + 0.035,
      0.008,
      offset - 0.12,
    );
    stripe.bezierCurveTo(
      -0.14,
      offset - 0.26,
      -0.37,
      offset - 0.42,
      -0.56,
      offset - 0.405,
    );
    stripe.bezierCurveTo(
      -0.67,
      offset - 0.405,
      -0.68,
      offset - 0.27,
      -0.57,
      offset - 0.26,
    );
    stripe.closePath();
    return extrude(stripe, 0.024, 0.008);
  });

  return [extrude(outline, 0.33, 0.047), ...stripes];
}

function KeyTag() {
  const [outline, upperStripe, lowerStripe] = useGeometries(keyTagGeometries);
  return (
    <>
      <mesh geometry={outline} castShadow>
        <Plastic color={cobalt} />
      </mesh>
      <mesh position={[0, 0.62, 0.181]}>
        <torusGeometry args={[0.234, 0.043, 12, 48]} />
        <Plastic color={cream} />
      </mesh>
      <mesh position={[0, 0.62, -0.181]}>
        <torusGeometry args={[0.234, 0.043, 12, 48]} />
        <Plastic color={cream} />
      </mesh>
      <mesh geometry={upperStripe} position={[0, 0, 0.221]}>
        <Plastic color={apricot} />
      </mesh>
      <mesh geometry={lowerStripe} position={[0, 0, 0.221]}>
        <Plastic color={cream} />
      </mesh>
    </>
  );
}

function hexSocket(radius: number) {
  const hole = new THREE.Path();
  for (let corner = 0; corner < 6; corner++) {
    const angle = (-corner * turn) / 6 + Math.PI / 2;
    const x = Math.cos(angle) * radius;
    const y = Math.sin(angle) * radius;
    if (corner === 0) hole.moveTo(x, y);
    else hole.lineTo(x, y);
  }
  hole.closePath();
  return hole;
}

function handwheelGeometries() {
  const outline = new THREE.Shape();
  for (let segment = 0; segment < 96; segment++) {
    const angle = (segment * turn) / 96;
    const lobe = Math.cos((angle - Math.PI / 2) * 3);
    const radius = 0.92 + 0.14 * lobe;
    const x = Math.cos(angle) * radius;
    const y = Math.sin(angle) * radius - 0.038;
    if (segment === 0) outline.moveTo(x, y);
    else outline.lineTo(x, y);
  }
  outline.closePath();
  outline.holes.push(hexSocket(0.26));

  for (let lobe = 0; lobe < 3; lobe++) {
    const angle = (lobe * turn) / 3;
    const cosine = Math.cos(angle);
    const sine = Math.sin(angle);
    const point = (x: number, y: number): [number, number] => [
      x * cosine - y * sine,
      x * sine + y * cosine,
    ];
    const slot = new THREE.Path();
    slot.moveTo(...point(-0.3, 0.57));
    slot.bezierCurveTo(
      ...point(-0.39, 0.72),
      ...point(-0.22, 0.89),
      ...point(0, 0.89),
    );
    slot.bezierCurveTo(
      ...point(0.22, 0.89),
      ...point(0.39, 0.72),
      ...point(0.3, 0.57),
    );
    slot.bezierCurveTo(
      ...point(0.24, 0.48),
      ...point(0.14, 0.48),
      ...point(0, 0.5),
    );
    slot.bezierCurveTo(
      ...point(-0.14, 0.48),
      ...point(-0.24, 0.48),
      ...point(-0.3, 0.57),
    );
    slot.closePath();
    outline.holes.push(slot);
  }

  const hub = new THREE.Shape().absarc(0, 0, 0.369, 0, turn, false);
  hub.holes.push(hexSocket(0.247));
  return [extrude(outline, 0.34, 0.042), extrude(hub, 0.079, 0.023)];
}

function Handwheel() {
  const [outline, hub] = useGeometries(handwheelGeometries);
  return (
    <>
      <mesh geometry={outline} castShadow>
        <Plastic color="#425EE8" />
      </mesh>
      <mesh geometry={hub} position={[0, 0, 0.249]}>
        <Plastic color={apricot} />
      </mesh>
      <mesh geometry={hub} position={[0, 0, -0.249]}>
        <Plastic color={apricot} />
      </mesh>
    </>
  );
}

export function PlaygroundModel({ kind }: { kind: 0 | 1 | 2 }) {
  if (kind === 0) return <Vase />;
  if (kind === 1) return <KeyTag />;
  return <Handwheel />;
}
