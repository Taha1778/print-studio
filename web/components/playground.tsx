"use client";

import { Canvas, ThreeEvent, useThree } from "@react-three/fiber";
import {
  CuboidCollider,
  Physics,
  RapierRigidBody,
  RigidBody,
  RoundCuboidCollider,
  useBeforePhysicsStep,
  useRapier,
} from "@react-three/rapier";
import { Suspense, useCallback, useEffect, useRef, useState } from "react";
import { MathUtils, Plane, Vector3 } from "three";
import { PlaygroundModel } from "./playground-models";

type Kind = 0 | 1 | 2;
type Point = [number, number, number];
type Activity = (kind: Kind, awake: boolean) => void;

const DRAG_PLANE = new Plane(new Vector3(0, 0, 1), 0);
const MOON_GRAVITY: Point = [0, -1.62, 0];
const COLLIDER_HALVES: Record<Kind, Point> = {
  0: [0.77, 1.02, 0.4],
  1: [0.75, 0.99, 0.15],
  2: [0.99, 0.92, 0.22],
};

function Piece({
  kind,
  position,
  scale,
  interactive,
  onActivity,
}: {
  kind: Kind;
  position: Point;
  scale: number;
  interactive: boolean;
  onActivity: Activity;
}) {
  const { gl, invalidate } = useThree();
  const { rapier } = useRapier();
  const body = useRef<RapierRigidBody>(null);
  const grab = useRef<{
    id: number;
    target: Vector3;
    offset: Vector3;
    previous: Vector3;
    velocity: Vector3;
    movedAt: number;
  } | null>(null);
  const point = useRef(new Vector3());
  const push = useRef(new Vector3());

  // Apply the pull through the solver so a held model still collides with the scene.
  useBeforePhysicsStep((world) => {
    const spring = grab.current;
    const piece = body.current;
    if (!spring || !piece) return;
    const current = piece.translation();
    const velocity = piece.linvel();
    const correction = push.current
      .set(spring.target.x - current.x, spring.target.y - current.y, 0)
      .multiplyScalar(15)
      .clampLength(0, 10 * scale);
    correction.set(correction.x - velocity.x, correction.y - velocity.y, 0);
    correction.clampLength(0, 65 * scale * world.timestep);
    piece.applyImpulse(correction.multiplyScalar(piece.mass()), true);
  });

  function beginGrab(event: ThreeEvent<PointerEvent>) {
    const piece = body.current;
    if (!interactive || !piece || grab.current || event.button !== 0) return;
    const hit = event.ray.intersectPlane(DRAG_PLANE, point.current);
    if (!hit) return;
    event.stopPropagation();
    const center = piece.translation();
    const offset = new Vector3(center.x - hit.x, center.y - hit.y, 0);
    grab.current = {
      id: event.pointerId,
      target: hit.clone().add(offset),
      offset,
      previous: hit.clone(),
      velocity: new Vector3(),
      movedAt: performance.now(),
    };
    piece.setBodyType(rapier.RigidBodyType.Dynamic, true);
    piece.setGravityScale(0, true);
    piece.setLinvel({ x: 0, y: 0, z: 0 }, true);
    piece.setAngvel({ x: 0, y: 0, z: 0 }, true);
    (event.target as unknown as Element).setPointerCapture(event.pointerId);
    gl.domElement.style.cursor = "grabbing";
    onActivity(kind, true);
    invalidate();
  }

  function moveGrab(event: ThreeEvent<PointerEvent>) {
    const spring = grab.current;
    if (spring?.id !== event.pointerId) return;
    event.stopPropagation();
    const hit = event.ray.intersectPlane(DRAG_PLANE, point.current);
    if (!hit) return;
    const time = performance.now();
    const seconds = Math.max((time - spring.movedAt) / 1000, 0.012);
    const sample = push.current
      .copy(hit)
      .sub(spring.previous)
      .divideScalar(seconds);
    spring.velocity.lerp(sample.clampLength(0, 11 * scale), 0.5);
    spring.previous.copy(hit);
    spring.target.copy(hit).add(spring.offset);
    spring.movedAt = time;
    invalidate();
  }

  function endGrab(event: ThreeEvent<PointerEvent>, toss: boolean) {
    const spring = grab.current;
    if (spring?.id !== event.pointerId) return;
    event.stopPropagation();
    grab.current = null;
    const piece = body.current;
    const age = performance.now() - spring.movedAt;
    const launch = spring.velocity
      .multiplyScalar(toss ? Math.max(0, 1 - age / 140) * 0.83 : 0)
      .clampLength(0, 7.6 * scale);
    const spin =
      (0.42 * (spring.offset.y * launch.x - spring.offset.x * launch.y)) /
      (scale * scale);
    piece?.setGravityScale(1, true);
    piece?.setLinvel(launch, true);
    piece?.setAngvel({ x: 0, y: 0, z: MathUtils.clamp(spin, -3.1, 3.1) }, true);
    gl.domElement.style.cursor = "";
    if (event.type !== "lostpointercapture") {
      const target = event.target as unknown as Element;
      if (target.hasPointerCapture(event.pointerId))
        target.releasePointerCapture(event.pointerId);
    }
    invalidate();
  }

  const [width, height, depth] = COLLIDER_HALVES[kind];
  return (
    <RigidBody
      ref={body}
      type="fixed"
      position={position}
      rotation={
        [
          [0.22, -0.26, -0.14],
          [0.16, -0.22, 0.19],
          [-0.16, 0.25, -0.18],
        ][kind] as Point
      }
      colliders={false}
      ccd
      linearDamping={0.19}
      angularDamping={0.65}
      enabledTranslations={[true, true, false]}
      enabledRotations={[false, false, true]}
      onWake={() => onActivity(kind, true)}
      onSleep={() => onActivity(kind, false)}
    >
      <RoundCuboidCollider
        args={[width * scale, height * scale, depth * scale, 0.09 * scale]}
        friction={0.62}
        restitution={0.24}
      />
      <group
        scale={scale}
        onPointerDown={beginGrab}
        onPointerMove={moveGrab}
        onPointerUp={(event) => endGrab(event, true)}
        onPointerCancel={(event) => endGrab(event, false)}
        onLostPointerCapture={(event) => endGrab(event, false)}
        onPointerOver={(event) => {
          if (!interactive) return;
          event.stopPropagation();
          if (gl.domElement.style.cursor !== "grabbing")
            gl.domElement.style.cursor = "grab";
        }}
        onPointerOut={() => {
          if (gl.domElement.style.cursor === "grab")
            gl.domElement.style.cursor = "";
        }}
      >
        <PlaygroundModel kind={kind} />
      </group>
    </RigidBody>
  );
}

function Scene({
  interactive,
  onActivity,
}: {
  interactive: boolean;
  onActivity: Activity;
}) {
  const { size, viewport } = useThree();
  const compact = size.width < 730;
  const width = viewport.width;
  const height = viewport.height;
  const scale = Math.min(
    compact ? 1.2 : 1.09,
    width / (compact ? 6.4 : 9),
    height / 5.4,
  );
  const floor = -height / 2 + 0.3;
  const positions: Point[] = compact
    ? [
        [width * 0.21, height * 0.245, 0],
        [-width * 0.26, -height * 0.255, 0],
        [width * 0.22, -height * 0.3, 0],
      ]
    : [
        [-width * 0.27, height * 0.2, 0],
        [width * 0.13, height * 0.105, 0],
        [width * 0.33, -height * 0.26, 0],
      ];

  return (
    <>
      <hemisphereLight args={["#f0f5ff", "#db9c7c", 1.18]} />
      <directionalLight
        position={[-3.8, 6, 6]}
        intensity={2.8}
        castShadow
        shadow-mapSize={[1024, 1024]}
        shadow-camera-left={-width / 2 - 1}
        shadow-camera-right={width / 2 + 1}
        shadow-camera-top={height / 2 + 1}
        shadow-camera-bottom={-height / 2 - 1}
        shadow-normalBias={0.025}
      />
      <directionalLight
        position={[4, 1.7, -2.5]}
        intensity={2.25}
        color="#fdf0e8"
      />
      <directionalLight
        position={[4, -2, 5]}
        intensity={0.48}
        color="#e8efff"
      />
      {([0, 1, 2] as const).map((kind) => (
        <Piece
          key={kind}
          kind={kind}
          position={positions[kind]}
          scale={scale}
          interactive={interactive}
          onActivity={onActivity}
        />
      ))}
      <RigidBody type="fixed" colliders={false}>
        <CuboidCollider
          args={[width / 2 + 0.2, 0.16, 2]}
          position={[0, floor - 0.16, 0]}
          friction={0.74}
          restitution={0.16}
        />
        <CuboidCollider
          args={[width / 2 + 0.2, 0.16, 2]}
          position={[0, height / 2 + 0.16, 0]}
        />
        <CuboidCollider
          args={[0.16, height / 2, 2]}
          position={[-width / 2 - 0.16, 0, 0]}
        />
        <CuboidCollider
          args={[0.16, height / 2, 2]}
          position={[width / 2 + 0.16, 0, 0]}
        />
      </RigidBody>
      <mesh
        position={[0, floor, 0]}
        rotation={[-Math.PI / 2, 0, 0]}
        receiveShadow
      >
        <planeGeometry args={[width, 4]} />
        <shadowMaterial opacity={0.19} />
      </mesh>
    </>
  );
}

export default function Playground() {
  const wrapper = useRef<HTMLDivElement>(null);
  const [visible, setVisible] = useState(true);
  const [active, setActive] = useState(false);
  const [reduced, setReduced] = useState(false);
  const [supported, setSupported] = useState(true);
  const awake = useRef(new Set<Kind>());
  useEffect(() => {
    const media = matchMedia("(prefers-reduced-motion: reduce)");
    const updateMotion = () => setReduced(media.matches);
    updateMotion();
    media.addEventListener("change", updateMotion);
    const canvas = document.createElement("canvas");
    const context = canvas.getContext("webgl2");
    setSupported(!!context);
    context?.getExtension("WEBGL_lose_context")?.loseContext();
    const observer = new IntersectionObserver(([entry]) =>
      setVisible(entry.isIntersecting),
    );
    if (wrapper.current) observer.observe(wrapper.current);
    return () => {
      observer.disconnect();
      media.removeEventListener("change", updateMotion);
    };
  }, []);

  const activity: Activity = useCallback((kind, value) => {
    if (value) awake.current.add(kind);
    else awake.current.delete(kind);
    setActive(awake.current.size > 0);
  }, []);

  return (
    <div
      className="playground"
      ref={wrapper}
      aria-label="Interactive example prints"
    >
      <div className="apricot-disc" />
      {supported ? (
        <div className="scene-canvas">
          <Canvas
            shadows
            dpr={[1, 1.5]}
            camera={{ position: [0, 0, 10], fov: 38 }}
            frameloop={visible && active && !reduced ? "always" : "demand"}
            gl={{ antialias: true, alpha: true }}
          >
            <Suspense fallback={null}>
              <Physics gravity={MOON_GRAVITY} paused={!visible || reduced}>
                <Scene interactive={!reduced} onActivity={activity} />
              </Physics>
            </Suspense>
          </Canvas>
        </div>
      ) : (
        <div className="fallback-objects" aria-hidden="true">
          <div className="fallback-tag">P</div>
          <div className="fallback-tag apricot">S</div>
        </div>
      )}
      <div className="scene-caption">
        {!reduced && supported && <span>Grab &amp; toss</span>}
        <span>Example prints</span>
      </div>
    </div>
  );
}
