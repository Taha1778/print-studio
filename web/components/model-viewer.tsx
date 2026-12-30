"use client";
import { Canvas, useThree } from "@react-three/fiber";
import { OrbitControls, Center, Bounds } from "@react-three/drei";
import {
  useEffect,
  useState,
  Suspense,
  Component,
  type ReactNode,
} from "react";
import * as THREE from "three";
import { STLLoader } from "three/examples/jsm/loaders/STLLoader.js";
import { ThreeMFLoader } from "three/examples/jsm/loaders/3MFLoader.js";
class PreviewBoundary extends Component<
  { children: ReactNode; onFailure: () => void },
  { failed: boolean }
> {
  state = { failed: false };
  static getDerivedStateFromError() {
    return { failed: true };
  }
  componentDidCatch() {
    this.props.onFailure();
  }
  render() {
    return this.state.failed ? (
      <div className="viewer-message">
        3D preview couldn’t open on this device. Try another browser before
        approving this model.
      </div>
    ) : (
      this.props.children
    );
  }
}
function Model({
  object,
  color,
  mapping,
  onReady,
}: {
  object: THREE.Object3D;
  color?: string;
  mapping: Record<string, string>;
  onReady?: (ready: boolean) => void;
}) {
  const invalidate = useThree((s) => s.invalidate);
  const key = JSON.stringify(mapping);
  useEffect(() => {
    const targets = new Map(
      Object.entries(mapping).map(([source, target]) => [
        source.toLowerCase(),
        new THREE.Color(target),
      ]),
    );
    const one = color ? new THREE.Color(color) : null;
    const temp = new THREE.Color();
    object.traverse((child) => {
      if (!(child instanceof THREE.Mesh)) return;
      const attr = child.geometry.getAttribute("color");
      if (attr) {
        // STL may embed vertex colours even when its display material does not
        // enable them. Render the updated attributes instead of a fixed tint.
        for (const material of Array.isArray(child.material)
          ? child.material
          : [child.material]) {
          if (!("color" in material)) continue;
          const m = material as THREE.MeshStandardMaterial;
          if (!m.vertexColors) {
            m.vertexColors = true;
            m.needsUpdate = true;
          }
          m.color.set("#ffffff");
        }
        if (!child.userData.originalColors)
          child.userData.originalColors = Float32Array.from(attr.array);
        const original = child.userData.originalColors as Float32Array;
        for (let i = 0; i < attr.count; i++) {
          temp.setRGB(
            original[i * 3],
            original[i * 3 + 1],
            original[i * 3 + 2],
          );
          const target = targets.get("#" + temp.getHexString()) || one;
          if (target) attr.setXYZ(i, target.r, target.g, target.b);
          else
            attr.setXYZ(
              i,
              original[i * 3],
              original[i * 3 + 1],
              original[i * 3 + 2],
            );
        }
        attr.needsUpdate = true;
      } else
        for (const material of Array.isArray(child.material)
          ? child.material
          : [child.material]) {
          if (!("color" in material)) continue;
          const m = material as THREE.MeshStandardMaterial;
          if (!m.userData.originalColor)
            m.userData.originalColor = "#" + m.color.getHexString();
          const target =
            targets.get(m.name) || targets.get(m.userData.originalColor) || one;
          if (target) m.color.copy(target);
          else m.color.set(m.userData.originalColor);
        }
    });
    invalidate();
    const frame = requestAnimationFrame(() => onReady?.(true));
    return () => {
      cancelAnimationFrame(frame);
      onReady?.(false);
    };
  }, [object, color, key, invalidate, onReady]);
  return (
    <Bounds fit clip observe margin={1.85}>
      <Center>
        <primitive object={object} />
      </Center>
    </Bounds>
  );
}
export default function ModelViewer({
  url,
  format,
  color,
  mapping = {},
  onReady,
}: {
  url: string;
  format: string;
  color?: string;
  mapping?: Record<string, string>;
  onReady?: (ready: boolean) => void;
}) {
  const [object, setObject] = useState<THREE.Object3D | null>(null),
    [error, setError] = useState(false);
  useEffect(() => {
    let alive = true;
    let current: THREE.Object3D | undefined;
    setObject(null);
    setError(false);
    fetch(url)
      .then((r) => {
        if (!r.ok) throw Error();
        return r.arrayBuffer();
      })
      .then((buffer) => {
        if (!alive) return;
        if (format === "stl") {
          const geometry = new STLLoader().parse(buffer);
          current = new THREE.Mesh(
            geometry,
            new THREE.MeshStandardMaterial({
              color: "#B9C3D4",
              roughness: 0.6,
              metalness: 0.05,
            }),
          );
        } else current = new ThreeMFLoader().parse(buffer);
        setObject(current!);
      })
      .catch(() => {
        if (alive) {
          setError(true);
          onReady?.(false);
        }
      });
    return () => {
      alive = false;
      current?.traverse((o) => {
        if (o instanceof THREE.Mesh) {
          o.geometry.dispose();
          for (const m of Array.isArray(o.material) ? o.material : [o.material])
            m.dispose();
        }
      });
    };
  }, [url, format]);
  if (error)
    return (
      <div className="viewer-message">
        We couldn’t display this model. Your original file is still saved.
      </div>
    );
  return (
    <div
      className="model-viewer"
      aria-label="3D preview of your uploaded model"
    >
      {!object ? (
        <div className="viewer-message">
          <span className="spinner" />
          Loading your model…
        </div>
      ) : (
        <PreviewBoundary onFailure={() => onReady?.(false)}>
          <Canvas
            frameloop="demand"
            dpr={[1, 1.5]}
            camera={{ position: [4, 3, 5], fov: 40 }}
          >
            <ambientLight intensity={1.8} />
            <directionalLight position={[4, 5, 4]} intensity={3} />
            <Suspense fallback={null}>
              <Model
                object={object}
                color={color}
                mapping={mapping}
                onReady={onReady}
              />
              <OrbitControls makeDefault enablePan={false} />
            </Suspense>
          </Canvas>
        </PreviewBoundary>
      )}
    </div>
  );
}
