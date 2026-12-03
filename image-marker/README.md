# Image Marker Studio

Nhận diện **thùng bằng 1 ảnh** với **ORB feature matching** (không AprilTag, không cần 6 mặt).

## Pipeline

1. Upload ảnh thùng (hoặc tạo pattern)  
2. **Đăng ký tracker** (extract ORB)  
3. Live camera → match template (vote ổn định)  
4. Homography + PnP → **bbox detect** + axes  
5. **Mở rộng box** 6 hướng (m) từ bbox pattern → ôm thùng 3D  
   - Trái/Phải/Trên/Dưới = nới mặt pattern  
   - Trước/Sau = độ sâu (cần pose PnP; không pose thì vẫn mở rộng planar 2D)

## Run

```bash
cd image-marker
npm install
npm run dev
```

http://localhost:3000

## Demo nhanh (camera detect pattern)

1. Mở app → chờ **OpenCV ready**  
2. Tab **Library** → bấm **Demo camera**  
   - Tạo pattern ORB-rich  
   - Đăng ký tracker  
   - Mở cửa sổ full màn hình  
3. Tab **Live** → Start camera → Start tracking  
4. Hướng webcam vào pattern trên màn / giấy in  

Nhập **cỡ in (m)** đúng cạnh thật trên màn/giấy để vector `t` / khoảng cách chính xác.

## Tips

- Ảnh **nhiều chi tiết** (logo, chữ, vân) — tránh mặt trơn một màu.  
- Bắt buộc **Đăng ký tracker** sau khi upload/tạo (hoặc dùng **Demo camera**).  
- Hay false detect → Settings tăng **Min inliers** / **Min matches**.  
## Calib camera (khoảng cách đúng)

Tab **Calib**:

1. Library: set **cỡ in (m)** đúng cạnh marker thật.  
2. Live: Start tracking, giữ detect ổn định.  
3. Đo thước khoảng cách camera → marker (m).  
4. Calib → nhập khoảng cách thật → **Fit + Apply**.  
5. Kiểm tra ‖t‖ ≈ khoảng cách thước.

Cũng hỗ trợ import JSON OpenCV (`camera_matrix` + `distortion_coefficients`) và chỉnh FOV / fx-fy tay.

Công thức: `f_new = f_old × (Z_thật / Z_đo)` — PnP scale theo focal.  


