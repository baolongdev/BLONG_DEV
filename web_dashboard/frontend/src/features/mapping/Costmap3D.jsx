"use client";

/**
 * Costmap3D — phủ costmap phân lớp lên scene 3D để đối chiếu với Map 2D.
 *
 * Dùng TEXTURE trên một mặt phẳng, KHÔNG phải InstancedMesh như OccupancyGrid3D:
 * costmap là lưới ĐẶC (đo thật: 238×238, ~7.5k ô có giá trị và sẽ tăng khi robot
 * quét thêm), mỗi ô một instance thì vừa tốn draw call vừa dựng lại toàn bộ mỗi
 * lần bản đồ đổi. Một texture RGBA + một plane thì chỉ upload lại pixel.
 *
 * Toạ độ: cùng quy ước Map2D — gốc world ở TÂM lưới, nên plane đặt tại (0,0) và
 * chỉ cần đúng kích thước width*res × height*res. Scene là Z-up (SceneZUp), mà
 * PlaneGeometry mặc định nằm trong mặt phẳng XY nên KHÔNG cần xoay.
 *
 * Đặt hơi cao hơn mặt sàn (Z_LIFT) để không z-fight với lưới sàn của scene.
 */
import { useEffect, useMemo, useRef } from "react";
import * as THREE from "three";

const Z_LIFT = 0.012;

/** costmap → texture RGBA. Cùng bảng màu Map2D để hai bên so được với nhau. */
function buildTexture(costmap) {
  const { width, height, data } = costmap;
  const px = new Uint8Array(width * height * 4);

  for (let i = 0; i < data.length; i++) {
    const c = data[i];
    // Ảnh texture có gốc ở góc dưới-trái và v tăng lên trên — cùng chiều với
    // grid (y tăng lên), nên KHÔNG lật ở đây. Map2D phải lật vì canvas 2D có y
    // tăng xuống dưới; chép nguyên logic đó sang là costmap lộn ngược.
    const o = i * 4;
    if (c === 255 || c === 0) { px[o + 3] = 0; continue; }  // unknown/free: trong suốt
    if (c === 254) {                                         // lethal
      px[o] = 239; px[o + 1] = 68; px[o + 2] = 68; px[o + 3] = 235;
    } else if (c === 253) {                                  // inscribed
      px[o] = 249; px[o + 1] = 115; px[o + 2] = 22; px[o + 3] = 205;
    } else {                                                 // vùng phình
      const t = c / 252;
      px[o] = Math.round(56 + t * 180);
      px[o + 1] = Math.round(189 - t * 130);
      px[o + 2] = Math.round(248 - t * 40);
      px[o + 3] = Math.round(45 + t * 140);
    }
  }

  const tex = new THREE.DataTexture(px, width, height, THREE.RGBAFormat);
  // NearestFilter: costmap là dữ liệu phân hạng (254/253/vùng phình), nội suy
  // tuyến tính sẽ trộn ra những mức chi phí KHÔNG TỒN TẠI ở ranh giới — nhìn
  // mượt hơn nhưng sai. Ô vuông sắc nét mới đúng bản chất lưới.
  tex.magFilter = THREE.NearestFilter;
  tex.minFilter = THREE.LinearFilter;
  tex.generateMipmaps = false;
  tex.needsUpdate = true;
  return tex;
}

export default function Costmap3D({ costmap, opacity = 0.75 }) {
  const texRef = useRef(null);

  const tex = useMemo(() => {
    if (!costmap) return null;
    return buildTexture(costmap);
  }, [costmap]);

  // Texture cũ phải dispose thủ công — three.js không tự thu hồi bộ nhớ GPU, và
  // bản đồ đổi liên tục nên rò rỉ tích luỹ rất nhanh.
  useEffect(() => {
    const prev = texRef.current;
    texRef.current = tex;
    return () => {
      if (prev && prev !== tex) prev.dispose();
    };
  }, [tex]);

  useEffect(() => () => {
    if (texRef.current) texRef.current.dispose();
  }, []);

  if (!costmap || !tex) return null;

  const w = costmap.width * costmap.resolution;
  const h = costmap.height * costmap.resolution;

  return (
    <mesh position={[0, 0, Z_LIFT]} renderOrder={2}>
      <planeGeometry args={[w, h]} />
      <meshBasicMaterial
        map={tex}
        transparent
        opacity={opacity}
        // depthWrite=false: lớp phủ nửa trong suốt, ghi depth sẽ chặn point
        // cloud phía sau và làm mất điểm quét ngay trên vùng costmap.
        depthWrite={false}
        side={THREE.DoubleSide}
      />
    </mesh>
  );
}
