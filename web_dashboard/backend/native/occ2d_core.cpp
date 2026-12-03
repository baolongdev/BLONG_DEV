// occ2d_core.cpp — nhân C++ cho occupancy_2d.py
//
// Chỉ port hai chỗ nóng đã đo được (profile 5 frame thật, tổng 91 ms/frame):
//
//     raycast      45.1 ms   49.3%   <-- ở đây
//     scatter_at   33.9 ms   37.1%   <-- và ở đây
//     to_world      4.3 ms    4.7%
//     to_cells      3.7 ms    4.1%
//     filter        2.5 ms    2.8%
//     clip          1.3 ms    1.4%
//
// Hai dòng đầu là 86% thời gian, nên phần còn lại cứ để numpy — port thêm chỉ
// thêm chỗ sai mà không nhanh hơn đáng kể.
//
// Vì sao numpy chậm ở đúng hai chỗ đó:
//
//   raycast: bản numpy tham số hoá mọi tia theo cùng biến t ∈ [0,1] rồi lấy mẫu
//   một lượt, nên phải cấp phát ma trận (n_rays × n_max) = 4486 × 600 ≈ 2.7M ô
//   cho MỖI mảng trung gian (t, valid, xs, ys, inside) — khoảng 40 MB đổ qua RAM
//   mỗi frame, trong khi chỉ ~270k ô là thật (10%). Phần lớn thời gian là ghi rồi
//   đọc lại bộ nhớ vô ích, không phải tính toán.
//
//   scatter_at: np.add.at / np.subtract.at là đường chậm có chủ ý của numpy —
//   nó phải cộng dồn đúng khi chỉ số lặp lại, nên không vector hoá được và chạy
//   qua vòng lặp buffered từng phần tử ở tầng C của numpy, kèm kiểm tra biên và
//   dispatch dtype cho từng phần tử.
//
// Bản C++ này gộp cả hai: đi Bresenham nguyên và ghi log-odds TRỰC TIẾP vào lưới
// ngay trong lúc đi. Không có mảng trung gian nào, không cấp phát, mỗi ô chạm
// đúng một lần đọc + một lần ghi.
//
// Bresenham nguyên thay cho lấy mẫu-rồi-làm-tròn: cùng tập ô (DDA làm tròn và
// Bresenham cho ra cùng kết quả trên trục dẫn) nhưng không hở, không trùng, và
// không cần chia số thực.
//
// Xây: make -C backend/native   (hoặc xem occ2d_native.py, nó tự gọi khi thiếu)
// Gọi qua ctypes — KHÔNG cần pybind11 (máy này chưa có, và một .so thuần thì
// không thêm dependency nào vào requirements).

#include <cstdint>
#include <cstddef>
#include <cmath>
#include <vector>
#include <queue>
#include <algorithm>
#include <unordered_map>

// Build dùng -fvisibility=hidden để mọi thứ mặc định là nội bộ, nên hai hàm cần
// gọi từ ctypes phải xin xuất ra tay. Thiếu cái này thì .so vẫn dựng xong nhưng
// nm -D không thấy symbol nào và ctypes báo "undefined symbol" lúc chạy.
#define OCC2D_API __attribute__((visibility("default")))

extern "C" {

// Ghi -miss dọc một tia, BỎ ô cuối (ô cuối là vật cản, sẽ +hit sau).
//
// Ô GỐC thì có ghi: bản numpy bắt đầu từ t=1 nên bỏ ô gốc rồi bù lại bằng đúng
// một lần -L_MISS, để lại -0.35 — vẫn nằm trên ngưỡng free (-0.6) nên chỗ robot
// đứng hiện ra "unknown". Ở đây mọi tia đều đi qua gốc nên nó bị kẹp về -clamp,
// tức là trống rõ ràng. Robot đang đứng ở đó thì chỗ đó trống.
static inline void walk_ray(float* g, int dim,
                            int x0, int y0, int x1, int y1,
                            float miss, float clamp_lo) {
    const int dx = std::abs(x1 - x0);
    const int dy = std::abs(y1 - y0);
    const int sx = (x0 < x1) ? 1 : -1;
    const int sy = (y0 < y1) ? 1 : -1;
    int err = dx - dy;
    int x = x0, y = y0;

    for (;;) {
        if (x == x1 && y == y1) break;
        // So sánh unsigned bắt luôn cả x < 0 (wrap thành số rất lớn) — một phép
        // so thay cho hai.
        if ((unsigned)x < (unsigned)dim && (unsigned)y < (unsigned)dim) {
            float* c = g + (size_t)y * (size_t)dim + (size_t)x;
            const float v = *c - miss;
            *c = (v < clamp_lo) ? clamp_lo : v;
        }
        const int e2 = err << 1;
        if (e2 > -dy) { err -= dy; x += sx; }
        if (e2 <  dx) { err += dx; y += sy; }
    }
}

// Gộp một frame vào lưới log-odds.
//
//   grid    : float32 C-contiguous, dim*dim (chính _logodds của Python)
//   ox,oy   : ô gốc tia (đã kẹp trong biên bởi Python)
//   rx,ry   : ô đích của từng tia, n_rays phần tử
//   hits    : chỉ số PHẲNG (y*dim+x) của ô có vật cản, n_hits phần tử
//   l_hit   : cộng cho ô vật cản
//   l_miss  : trừ cho ô trống (cộng dồn nếu nhiều tia đi qua — giống subtract.at)
//   l_clamp : biên kẹp, lưới luôn ở trong [-l_clamp, +l_clamp]
//
// Thứ tự MISS trước HIT là bắt buộc: một ô vừa là đích của tia này lại nằm giữa
// tia khác thì kết quả cuối phải là occupied, không thì tường tự xoá chính nó.
OCC2D_API void occ2d_integrate(float* grid, int dim,
                     int ox, int oy,
                     const int32_t* rx, const int32_t* ry, int32_t n_rays,
                     const int64_t* hits, int32_t n_hits,
                     float l_hit, float l_miss, float l_clamp) {
    const float lo = -l_clamp;
    for (int32_t i = 0; i < n_rays; ++i) {
        walk_ray(grid, dim, ox, oy, (int)rx[i], (int)ry[i], l_miss, lo);
    }

    const size_t n_cells = (size_t)dim * (size_t)dim;
    for (int32_t k = 0; k < n_hits; ++k) {
        const int64_t idx = hits[k];
        if (idx < 0 || (size_t)idx >= n_cells) continue;
        float* c = grid + idx;
        const float v = *c + l_hit;
        *c = (v > l_clamp) ? l_clamp : v;
    }
}

// ===========================================================================
// TÌM ĐƯỜNG — A* trên chính lưới occupancy
// ===========================================================================
//
// Lưới vào là bản đã đóng gói của _pack(): 0 = chưa biết, 1 = trống, 2 = vật cản.
//
// Ba bước, tất cả trong C++ để một lần gọi là xong:
//
//   1. Khoảng cách tới vật cản gần nhất (BFS đa nguồn) — dùng cho cả việc phình
//      vật cản theo bán kính robot lẫn việc ưu tiên đi giữa lối đi.
//   2. A* 8 hướng trên các ô đi được.
//   3. Rút gọn đường bằng kiểm tra tầm nhìn (string pulling) — A* cho ra đường
//      bám lưới hình bậc thang, rút gọn xong còn vài waypoint thẳng.
//
// Vì sao BFS 8 hướng (khoảng cách Chebyshev) chứ không phải Euclid thật: Chebyshev
// luôn NHỎ HƠN HOẶC BẰNG Euclid, nên "dist <= bán kính" chặn NHIỀU ô hơn hình
// tròn thật — sai về phía an toàn. Vùng chặn là hình vuông chứ không phải tròn,
// hơi rộng ở góc chéo, đổi lại không cần căn bậc hai và không bao giờ cho ra
// đường sát tường hơn mức đã khai báo.

// Mã lỗi trả về (âm) — Python dịch sang thông báo cho người dùng.
enum {
    PLAN_ERR_BOUNDS  = -1,  // start/goal ngoài lưới
    PLAN_ERR_START   = -2,  // ô robot đang đứng bị chặn (quá sát vật cản)
    PLAN_ERR_GOAL    = -3,  // ô đích bị chặn
    PLAN_ERR_NOPATH  = -4,  // không có đường nối
    PLAN_ERR_TRUNC   = -5,  // đường dài hơn out_xy chứa được
};

// Khoảng cách (theo ô, Chebyshev) từ mỗi ô tới ô vật cản gần nhất.
// Ô nào không với tới thì để INT_LARGE — coi như thoáng.
static void obstacle_distance(const uint8_t* grid, int dim,
                              std::vector<int32_t>& dist) {
    const size_t n = (size_t)dim * (size_t)dim;
    const int32_t FAR = 1 << 20;
    dist.assign(n, FAR);

    // Hàng đợi phẳng thay cho std::queue: BFS này chạm mọi ô nhiều nhất một lần
    // nên biết trước dung lượng, khỏi cấp phát từng nút.
    std::vector<int32_t> q(n);
    size_t head = 0, tail = 0;

    for (size_t i = 0; i < n; ++i) {
        if (grid[i] == 2) { dist[i] = 0; q[tail++] = (int32_t)i; }
    }

    while (head < tail) {
        const int32_t cur = q[head++];
        const int cx = cur % dim;
        const int cy = cur / dim;
        const int32_t nd = dist[cur] + 1;
        for (int dy = -1; dy <= 1; ++dy) {
            for (int dx = -1; dx <= 1; ++dx) {
                if (!dx && !dy) continue;
                const int nx = cx + dx, ny = cy + dy;
                if ((unsigned)nx >= (unsigned)dim || (unsigned)ny >= (unsigned)dim) continue;
                const size_t ni = (size_t)ny * (size_t)dim + (size_t)nx;
                if (dist[ni] <= nd) continue;
                dist[ni] = nd;
                q[tail++] = (int32_t)ni;
            }
        }
    }
}

// Ô có đi được không: phải cách vật cản hơn bán kính robot, và nếu không cho đi
// vào vùng chưa biết thì phải là ô trống hẳn.
static inline bool passable(const uint8_t* grid, const std::vector<int32_t>& dist,
                           size_t idx, int radius, int allow_unknown) {
    if (grid[idx] == 2) return false;
    if (!allow_unknown && grid[idx] != 1) return false;
    return dist[idx] > radius;
}

// Tham số giá đi lại — gom một chỗ để A* và phép rút gọn dùng CHUNG đúng một
// công thức. Trước đây rút gọn chỉ hỏi "đoạn này có đi được không" nên nó xoá
// sạch công của A*: đường đã được clearance kéo ra giữa hành lang bị kéo thẳng
// về sát tường, vì đoạn thẳng sát tường vẫn "đi được".
struct CostModel {
    const uint8_t* grid;
    const std::vector<int32_t>* dist;
    int dim;
    int radius;
    int allow_unknown;
    int clearance_cells;
    float clearance_weight;
    float unknown_cost;
};

static const float SQ2 = 1.41421356f;

// Theta* (xem occ2d_plan_path): trần khoảng cách Chebyshev cho phép kiểm tra
// line-of-sight từ ông (came[came[...]]) tới hàng xóm. line_cost() là một
// lượt Bresenham nên giá tăng theo độ dài đoạn — không chặn thì một chuỗi
// nhảy thẳng liên tiếp trong phòng trống có thể khiến "ông" ở rất xa, và mỗi
// lần nới lỏng sau đó lại quét một đoạn Bresenham ngày càng dài, kéo A* chậm
// hơn hẳn so với bản gốc. 80 ô ~ 4 m (lưới 0.05 m/ô) đủ để xoá zig-zag 45°
// trong hành lang/phòng bình thường mà vẫn giữ trần chi phí mỗi lần nới lỏng.
static const int LOS_MAX_CELLS = 80;

// Giá để BƯỚC VÀO ô ni (giá gắn với ô đích, không phải ô nguồn).
static inline float step_cost(const CostModel& m, size_t ni, bool diag) {
    float step = diag ? SQ2 : 1.0f;
    if (m.grid[ni] != 1) step *= m.unknown_cost;
    const int32_t d = (*m.dist)[ni];
    if (m.clearance_weight > 0.0f && d < m.clearance_cells) {
        step += m.clearance_weight * (float)(m.clearance_cells - d);
    }
    return step;
}

// Giá đi dọc đoạn thẳng a→b, hoặc -1 nếu đoạn đó không đi được.
//
// Dùng ĐÚNG bộ luật của A* (kể cả cấm lách chéo qua góc) nên hai bên so sánh
// được với nhau. Không có phần cấm lách chéo ở đây thì Bresenham trên đường chéo
// thuần nhảy thẳng qua khe giữa hai vật cản kề chéo — cả hai ô chặn đều bị bỏ
// qua vì đường đi không bước vào ô nào trong số chúng.
static float line_cost(const CostModel& m, int x0, int y0, int x1, int y1) {
    const int dim = m.dim;
    if ((unsigned)x0 >= (unsigned)dim || (unsigned)y0 >= (unsigned)dim) return -1.0f;
    if (!passable(m.grid, *m.dist, (size_t)y0 * (size_t)dim + (size_t)x0,
                  m.radius, m.allow_unknown)) return -1.0f;

    const int dx = std::abs(x1 - x0), dy = std::abs(y1 - y0);
    const int sx = (x0 < x1) ? 1 : -1, sy = (y0 < y1) ? 1 : -1;
    int err = dx - dy, x = x0, y = y0;
    float total = 0.0f;

    while (x != x1 || y != y1) {
        const int px = x, py = y;
        const int e2 = err << 1;
        if (e2 > -dy) { err -= dy; x += sx; }
        if (e2 <  dx) { err += dx; y += sy; }

        if ((unsigned)x >= (unsigned)dim || (unsigned)y >= (unsigned)dim) return -1.0f;
        const size_t ni = (size_t)y * (size_t)dim + (size_t)x;
        if (!passable(m.grid, *m.dist, ni, m.radius, m.allow_unknown)) return -1.0f;

        const bool diag = (x != px) && (y != py);
        if (diag) {
            const size_t a = (size_t)py * (size_t)dim + (size_t)x;
            const size_t b = (size_t)y  * (size_t)dim + (size_t)px;
            if (!passable(m.grid, *m.dist, a, m.radius, m.allow_unknown)) return -1.0f;
            if (!passable(m.grid, *m.dist, b, m.radius, m.allow_unknown)) return -1.0f;
        }
        total += step_cost(m, ni, diag);
    }
    return total;
}

// Ô đi được gần (gx,gy) nhất, tìm bằng BFS lan dần. Dùng khi người dùng bấm vào
// điểm nằm trong tường hoặc trong vùng phình an toàn — thay vì báo lỗi thì kéo
// đích ra chỗ hợp lệ gần nhất, bấm chuột không bao giờ chính xác từng ô 5 cm.
// Trả 1 và ghi (out[0],out[1]) nếu tìm được, 0 nếu không.
OCC2D_API int occ2d_nearest_free(const uint8_t* grid, int dim,
                                 int gx, int gy, int radius, int allow_unknown,
                                 int max_radius, int32_t* out) {
    if ((unsigned)gx >= (unsigned)dim || (unsigned)gy >= (unsigned)dim) return 0;

    std::vector<int32_t> dist;
    obstacle_distance(grid, dim, dist);

    if (passable(grid, dist, (size_t)gy * (size_t)dim + (size_t)gx, radius, allow_unknown)) {
        out[0] = gx; out[1] = gy;
        return 1;
    }
    // Quét theo vành vuông bán kính tăng dần: vành đầu tiên có ô hợp lệ thì đó
    // là ô gần nhất (sai số dưới một ô do dùng vành vuông thay vì vành tròn).
    for (int r = 1; r <= max_radius; ++r) {
        for (int dy = -r; dy <= r; ++dy) {
            for (int dx = -r; dx <= r; ++dx) {
                if (std::max(std::abs(dx), std::abs(dy)) != r) continue;  // chỉ viền
                const int nx = gx + dx, ny = gy + dy;
                if ((unsigned)nx >= (unsigned)dim || (unsigned)ny >= (unsigned)dim) continue;
                if (passable(grid, dist, (size_t)ny * (size_t)dim + (size_t)nx,
                             radius, allow_unknown)) {
                    out[0] = nx; out[1] = ny;
                    return 1;
                }
            }
        }
    }
    return 0;
}

// A* + rút gọn. Trả số waypoint đã ghi vào out_xy (cặp x,y), hoặc mã lỗi âm.
//
//   radius_cells     : bán kính robot theo ô — vật cản phình ra đúng chừng này
//   clearance_cells  : muốn cách vật cản bao nhiêu ô cho "thoải mái"
//   clearance_weight : giá phụ mỗi ô thiếu so với clearance_cells. 0 = đi đường
//                      ngắn nhất kể cả sát tường; càng lớn càng ép đi giữa lối.
//   unknown_cost     : hệ số giá khi đi qua ô chưa biết (>1 thì tránh, nhưng vẫn
//                      đi nếu không còn lối nào — bản đồ mới quét đa phần là
//                      unknown, chặn hẳn thì gần như không bao giờ ra đường)
OCC2D_API int occ2d_plan_path(const uint8_t* grid, int dim,
                              int sx, int sy, int gx, int gy,
                              int radius_cells, int clearance_cells,
                              float clearance_weight,
                              int allow_unknown, float unknown_cost,
                              int32_t* out_xy, int max_pts) {
    if ((unsigned)sx >= (unsigned)dim || (unsigned)sy >= (unsigned)dim) return PLAN_ERR_BOUNDS;
    if ((unsigned)gx >= (unsigned)dim || (unsigned)gy >= (unsigned)dim) return PLAN_ERR_BOUNDS;
    if (max_pts < 2) return PLAN_ERR_TRUNC;

    const size_t n = (size_t)dim * (size_t)dim;
    std::vector<int32_t> dist;
    obstacle_distance(grid, dim, dist);

    const size_t start = (size_t)sy * (size_t)dim + (size_t)sx;
    const size_t goal  = (size_t)gy * (size_t)dim + (size_t)gx;
    if (!passable(grid, dist, start, radius_cells, allow_unknown)) return PLAN_ERR_START;
    if (!passable(grid, dist, goal,  radius_cells, allow_unknown)) return PLAN_ERR_GOAL;

    const CostModel m{grid, &dist, dim, radius_cells, allow_unknown,
                      clearance_cells, clearance_weight, unknown_cost};

    const float INF = 1e30f;
    std::vector<float> g(n, INF);
    std::vector<int32_t> came(n, -1);
    std::vector<uint8_t> closed(n, 0);

    struct Node {
        float f;
        int32_t idx;
        bool operator<(const Node& o) const { return f > o.f; }  // min-heap
    };
    std::priority_queue<Node> open;

    auto heur = [&](int x, int y) -> float {
        // Octile: khớp đúng bộ nước đi 8 hướng nên không bao giờ ước lượng vượt
        // (điều kiện để A* còn cho đường tối ưu).
        const int dx = std::abs(x - gx), dy = std::abs(y - gy);
        const int lo = std::min(dx, dy), hi = std::max(dx, dy);
        return (float)(hi - lo) + SQ2 * (float)lo;
    };

    g[start] = 0.0f;
    open.push({heur(sx, sy), (int32_t)start});

    bool found = false;
    while (!open.empty()) {
        const Node cur = open.top();
        open.pop();
        const size_t ci = (size_t)cur.idx;
        if (closed[ci]) continue;   // bản cũ còn sót trong heap
        closed[ci] = 1;
        if (ci == goal) { found = true; break; }

        const int cx = (int)(ci % (size_t)dim);
        const int cy = (int)(ci / (size_t)dim);

        for (int dy = -1; dy <= 1; ++dy) {
            for (int dx = -1; dx <= 1; ++dx) {
                if (!dx && !dy) continue;
                const int nx = cx + dx, ny = cy + dy;
                if ((unsigned)nx >= (unsigned)dim || (unsigned)ny >= (unsigned)dim) continue;
                const size_t ni = (size_t)ny * (size_t)dim + (size_t)nx;
                if (closed[ni]) continue;
                if (!passable(grid, dist, ni, radius_cells, allow_unknown)) continue;

                // Không cho lách chéo qua khe giữa hai vật cản: đi chéo chỉ hợp
                // lệ khi cả hai ô kề trực giao đều đi được. Thiếu kiểm tra này
                // thì đường sẽ xuyên qua góc tường theo đúng nghĩa hình học.
                if (dx && dy) {
                    const size_t a = (size_t)cy * (size_t)dim + (size_t)nx;
                    const size_t b = (size_t)ny * (size_t)dim + (size_t)cx;
                    if (!passable(grid, dist, a, radius_cells, allow_unknown)) continue;
                    if (!passable(grid, dist, b, radius_cells, allow_unknown)) continue;
                }

                // Theta* (Nash et al. 2007), sửa cho hợp cost model có phạt
                // clearance của ta: A* thường chỉ nối ni qua CURRENT (Path 1),
                // nên đường luôn bẻ góc bội số 45° dù hai điểm nhìn thẳng được
                // nhau. Theta* thử thêm Path 2 — nối thẳng ni tới ÔNG của
                // current (came[ci]) nếu nhìn thấy nhau (line_cost() dùng
                // ĐÚNG cost model, kể cả cấm lách chéo qua góc) — rồi lấy
                // phương án nào rẻ hơn. Lý thuyết Theta* gốc giả định cost
                // thuần khoảng cách Euclid nên Path 2 luôn thắng nếu nhìn
                // thấy nhau (bất đẳng thức tam giác); ở đây cost có phạt
                // clearance nên KHÔNG giả định vậy — phải so hai giá thật.
                float ng = g[ci] + step_cost(m, ni, dx && dy);
                int32_t parent_of = (int32_t)ci;

                const int32_t gp = came[ci];
                if (gp >= 0) {
                    const int gpx = (int)((size_t)gp % (size_t)dim);
                    const int gpy = (int)((size_t)gp / (size_t)dim);
                    const int cheb = std::max(std::abs(nx - gpx), std::abs(ny - gpy));
                    if (cheb <= LOS_MAX_CELLS) {
                        const float lc = line_cost(m, gpx, gpy, nx, ny);
                        if (lc >= 0.0f) {
                            const float ng2 = g[(size_t)gp] + lc;
                            if (ng2 < ng) {
                                ng = ng2;
                                parent_of = gp;
                            }
                        }
                    }
                }

                if (ng < g[ni]) {
                    g[ni] = ng;
                    came[ni] = parent_of;
                    open.push({ng + heur(nx, ny), (int32_t)ni});
                }
            }
        }
    }

    if (!found) return PLAN_ERR_NOPATH;

    // Truy vết ngược rồi đảo lại — đường thô, bám lưới từng ô.
    std::vector<int32_t> raw;
    for (int32_t p = (int32_t)goal; p != -1; p = came[(size_t)p]) raw.push_back(p);
    std::reverse(raw.begin(), raw.end());

    // Rút gọn: từ mỗi mốc đã giữ, nhảy tới ô XA NHẤT mà đi thẳng tới KHÔNG ĐẮT
    // HƠN đường A* đã tìm, rồi lặp lại. Đường bậc thang hàng trăm ô rút xuống còn
    // vài waypoint.
    //
    // Điều kiện phải là "không đắt hơn", không phải "đi được": g[] của A* đã gồm
    // cả giá clearance, nên so bằng giá thì đoạn thẳng nào lao sát tường sẽ đắt
    // hơn khúc đường vòng giữa hành lang và bị loại — giữ đúng ý của clearance.
    // Nếu chỉ hỏi "đi được không" thì rút gọn kéo thẳng đường về sát tường, xoá
    // sạch công của A*.
    const float SHORTCUT_EPS = 1e-3f;
    std::vector<int32_t> keep;
    keep.push_back(raw.front());
    size_t i = 0;
    while (i + 1 < raw.size()) {
        const int ax = (int)(raw[i] % (size_t)dim), ay = (int)(raw[i] / (size_t)dim);
        const float ga = g[(size_t)raw[i]];
        size_t best = i + 1;
        for (size_t j = raw.size() - 1; j > i + 1; --j) {
            const int bx = (int)(raw[j] % (size_t)dim), by = (int)(raw[j] / (size_t)dim);
            const float lc = line_cost(m, ax, ay, bx, by);
            if (lc < 0.0f) continue;                       // đoạn không đi được
            if (lc <= g[(size_t)raw[j]] - ga + SHORTCUT_EPS) {
                best = j;
                break;
            }
        }
        keep.push_back(raw[best]);
        i = best;
    }

    if ((int)keep.size() > max_pts) return PLAN_ERR_TRUNC;
    for (size_t k = 0; k < keep.size(); ++k) {
        out_xy[2 * k]     = (int32_t)(keep[k] % (size_t)dim);
        out_xy[2 * k + 1] = (int32_t)(keep[k] / (size_t)dim);
    }
    return (int)keep.size();
}

// ---------------------------------------------------------------------------
// Gom cụm điểm (Euclidean clustering) cho phát hiện vật thể.
//
// Thay bản Python trong obstacle_detection._euclidean_clustering: bản đó là BFS
// thuần Python, mỗi điểm quét 27 voxel kề, nên với ~46k điểm phi-ground thì một
// lần gọi mất ~60 GIÂY — đo trên robot này. Muốn theo dõi vật DI CHUYỂN thì
// phải chạy vài Hz, nên vòng lặp này bắt buộc phải ở C++.
//
// Cách làm: băm điểm vào voxel cạnh eps, rồi BFS trên đồ thị kề voxel. Hai điểm
// cách nhau <= eps chắc chắn nằm cùng voxel hoặc voxel kề, nên chỉ cần quét 27
// ô — nhưng vẫn kiểm tra khoảng cách THẬT, vì "cùng voxel kề" không đồng nghĩa
// "trong bán kính eps" (góc voxel xa tới eps*sqrt(3)).
//
// pts     : [n][3] float32, toạ độ WORLD (mét)
// labels  : [n] int32 ra, id cụm của từng điểm, -1 = nhiễu (cụm nhỏ hơn min_pts)
// trả về  : số cụm, hoặc -1 nếu tham số sai
OCC2D_API int occ2d_cluster(const float* pts, int n, float eps, int min_pts,
                            int32_t* labels) {
    if (!pts || !labels || n <= 0 || eps <= 0.0f) return -1;

    // Khoá voxel gộp 3 chiều thành 1 số 64-bit để dùng hash map phẳng.
    // Toạ độ chia eps rồi floor; +2^20 để số âm không làm hỏng phép dịch bit.
    const float inv = 1.0f / eps;
    std::vector<int64_t> key(n);
    std::unordered_map<int64_t, std::vector<int>> grid;
    grid.reserve((size_t)n * 2);

    for (int i = 0; i < n; ++i) {
        const int64_t gx = (int64_t)std::floor(pts[3*i + 0] * inv) + (1 << 20);
        const int64_t gy = (int64_t)std::floor(pts[3*i + 1] * inv) + (1 << 20);
        const int64_t gz = (int64_t)std::floor(pts[3*i + 2] * inv) + (1 << 20);
        key[i] = (gx << 42) | (gy << 21) | gz;
        grid[key[i]].push_back(i);
    }

    for (int i = 0; i < n; ++i) labels[i] = -1;

    const float eps2 = eps * eps;
    std::vector<char> seen(n, 0);
    std::vector<int> queue, members;
    int ncluster = 0;

    for (int s = 0; s < n; ++s) {
        if (seen[s]) continue;
        seen[s] = 1;
        queue.clear(); members.clear();
        queue.push_back(s);

        // BFS: dùng chỉ số đọc thay vì pop_front để không phải dịch mảng.
        for (size_t qi = 0; qi < queue.size(); ++qi) {
            const int idx = queue[qi];
            members.push_back(idx);
            const int64_t k = key[idx];
            const float px = pts[3*idx], py = pts[3*idx+1], pz = pts[3*idx+2];

            for (int dx = -1; dx <= 1; ++dx)
            for (int dy = -1; dy <= 1; ++dy)
            for (int dz = -1; dz <= 1; ++dz) {
                const int64_t nk = k + ((int64_t)dx << 42)
                                     + ((int64_t)dy << 21) + (int64_t)dz;
                auto it = grid.find(nk);
                if (it == grid.end()) continue;
                for (int j : it->second) {
                    if (seen[j]) continue;
                    // Kiểm tra bán kính thật — voxel kề không đảm bảo <= eps.
                    const float ddx = pts[3*j]   - px;
                    const float ddy = pts[3*j+1] - py;
                    const float ddz = pts[3*j+2] - pz;
                    if (ddx*ddx + ddy*ddy + ddz*ddz <= eps2) {
                        seen[j] = 1;
                        queue.push_back(j);
                    }
                }
            }
        }

        // Cụm quá nhỏ để lại nhãn -1 (nhiễu) — KHÔNG cấp id, nếu không mỗi hạt
        // bụi lơ lửng lại thành một "vật thể" nhấp nháy trên bản đồ.
        if ((int)members.size() >= min_pts) {
            for (int m : members) labels[m] = ncluster;
            ++ncluster;
        }
    }
    return ncluster;
}

// ---------------------------------------------------------------------------
// Costmap phân lớp (layered costmap, Lu et al. 2014) — gộp thành MỘT lưới chi
// phí 0-254 đúng quy ước ROS costmap_2d:
//
//     254 = LETHAL     ô có vật cản
//     253 = INSCRIBED  cách vật cản < bán kính robot -> chạm chắc chắn
//     1-252            vùng phình (inflation), càng xa càng rẻ
//     0   = FREE       thoải mái
//     255 = UNKNOWN    chưa quét tới (ROS dùng riêng giá trị này)
//
// Hai lớp của bài viết được xếp chồng ở đây:
//   - obstacle layer : ô grid == 2
//   - inflation layer: hàm mũ theo khoảng cách tới vật cản gần nhất
//
// Dùng suy giảm MŨ chứ không tuyến tính như ví dụ đơn giản trong bài: đó là
// công thức ROS costmap_2d thật sự dùng, và nó giữ chi phí cao sát vật cản rồi
// tụt nhanh — đường đi bám giữa hành lang thay vì cắt sát mép tường.
//
//     cost = 252 * exp(-w * (d - r_insc))     với r_insc < d < r_inflate
//
// dist_cells là khoảng cách BFS 8 hướng (số ô), không phải Euclid — rẻ hơn
// nhiều và sai lệch tối đa ~8% ở đường chéo, không đáng kể so với độ phân giải.
//
// grid      : [dim*dim] uint8, 0 unknown / 1 free / 2 occupied
// out       : [dim*dim] uint8, costmap kết quả
// r_insc    : bán kính robot (ô) — trong khoảng này là chắc chắn chạm
// r_infl    : bán kính phình (ô) — ngoài khoảng này chi phí = 0
// weight    : hệ số suy giảm, lớn = tụt nhanh (ROS mặc định ~10 với đơn vị mét)
// mark_unknown : 1 = ô chưa quét ghi 255; 0 = coi như free (0)
OCC2D_API void occ2d_costmap(const uint8_t* grid, int dim,
                             int r_insc, int r_infl, float weight,
                             int mark_unknown, uint8_t* out) {
    if (!grid || !out || dim <= 0) return;
    const size_t n = (size_t)dim * (size_t)dim;

    std::vector<int32_t> dist;
    obstacle_distance(grid, dim, dist);   // dùng lại BFS của planner

    if (r_infl < r_insc) r_infl = r_insc;
    const float w = (weight > 0.0f) ? weight : 1.0f;

    for (size_t i = 0; i < n; ++i) {
        const uint8_t cell = grid[i];
        if (cell == 2) { out[i] = 254; continue; }          // LETHAL
        if (cell == 0 && mark_unknown) { out[i] = 255; continue; }  // UNKNOWN

        const int32_t d = dist[i];
        if (d <= r_insc) {
            // Tâm robot ở đây thì thân đã chạm vật cản — không phải "đắt", mà
            // là KHÔNG ĐI ĐƯỢC. Tách khỏi 254 để planner phân biệt được ô có
            // vật cản thật với ô chỉ quá sát.
            out[i] = 253;
        } else if (d >= r_infl) {
            out[i] = 0;
        } else {
            // Chuẩn hoá theo BỀ RỘNG VÙNG PHÌNH, không phải theo dim: chia cho
            // dim thì cùng một `weight` cho ra đường cong khác nhau tuỳ kích
            // thước lưới, và với dim=800 thì số mũ gần 0 → costmap phẳng lì.
            const float span = (float)(r_infl - r_insc);
            const float t = (float)(d - r_insc) / (span > 0.0f ? span : 1.0f);
            const float e = std::exp(-w * t);
            int v = (int)(252.0f * e);
            // Kẹp về [1,252]: 0 nghĩa là "thoải mái", mà trong vùng phình thì
            // không ô nào thoải mái cả — để lọt 0 là planner cắt sát tường.
            if (v < 1) v = 1;
            if (v > 252) v = 252;
            out[i] = (uint8_t)v;
        }
    }
}

// Để Python kiểm tra .so nạp được và khớp phiên bản trước khi tin vào nó.
// ABI 2: thêm occ2d_plan_path + occ2d_nearest_free.
// ABI 3: thêm occ2d_cluster.
// ABI 4: thêm occ2d_costmap.
OCC2D_API int occ2d_abi_version(void) { return 4; }

}  // extern "C"
