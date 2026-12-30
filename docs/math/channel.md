# Đặc tả mô hình toán cho bộ sinh kênh UL-SRS (`channel`)

Tài liệu này chốt quy ước tọa độ, hình học, pha, steering vector và mô hình biên độ dùng chung giữa `channel` (`simulate()`), `dsp` (`range_doppler()`, SVD, CFAR, AoA) và `tracker`. Mọi đại lượng dùng đơn vị **SI** (`m`, `s`, `m/s`, `Hz`, `rad`), ngoại trừ hệ số tỉ lệ công suất ghi rõ hậu tố `_db` (`dB`).

**Hằng số vật lý:** tốc độ ánh sáng trong chân không $c = 299\,792\,458\ \text{m/s}$ (`scipy.constants.c`), bước sóng sóng mang $\lambda = c / f_c$. Với $f_c = 3{,}75\ \text{GHz}$, $\lambda \approx 0{,}079945\ \text{m} \approx 8{,}0\ \text{cm}$.

---

## 1. Hệ tọa độ và ký hiệu

Toàn bộ vị trí và vận tốc biểu diễn trong hệ cục bộ **Đông – Bắc – Lên (ENU)**, gốc $\mathbf{0} = (0, 0, 0)$ đặt trên mặt đất ngay dưới gNB gần Cảng hàng không quốc tế Tân Sơn Nhất (`channel.origin_wgs84` trong [config/base.yaml](../../config/base.yaml)):

- $\mathbf{p}_{\text{gNB}} \in \mathbb{R}^3$: tâm pha mảng anten thu tại gNB (`channel.gnb_m`, mặc định `[0, 0, 25]` m).
- $\mathbf{p}_{\text{UE}, u} \in \mathbb{R}^3$, $u \in \{0, \dots, U-1\}$: vị trí các UE phát SRS cố định (`channel.ues_m`, $U = 2$).
- $\mathbf{p}_{\text{ref}, \ell} \in \mathbb{R}^3$, $\ell \in \{0, \dots, L_{\text{ref}}-1\}$: vị trí các điểm phản xạ tĩnh đại diện nhà ga và công trình (`channel.reflectors`).
- $\mathbf{p}_{\text{UAV}}(t), \mathbf{v}_{\text{UAV}}(t) \in \mathbb{R}^3$: vị trí và vận tốc UAV tại thời điểm $t$ (s).

Trong một khoảng xử lý kết hợp (CPI) bắt đầu tại $t_{\text{start}}$, các thời điểm phát SRS là:

$$
t_m = t_{\text{start}} + m \, T_{\text{SRS}}, \qquad m = 0, 1, \dots, M - 1, \qquad T_{\text{CPI}} = M \, T_{\text{SRS}},
$$

> *Nguồn:* Gurung et al. (2026), *5G ISAC-Based UAV Detection and 3-D Tracking Using Uplink Sounding Reference Signals on an End-to-End O-RAN Simulation Testbed* (`arXiv:2608.05826`), Sec. III-C, Eq. (12).

với $T_{\text{SRS}} = 2{,}5\ \text{ms}$ *(giả định)* và $M = 128$, suy ra $T_{\text{CPI}} = 0{,}32\ \text{s}$.

---

## 2. Hình học hai trạm: $R_1$, $R_2$, $L$, quãng đường thừa và độ trễ $\tau$

Xét một cặp UE thứ $u$ – gNB và một điểm tán xạ tại $\mathbf{p}(t)$:

| Đại lượng | Ký hiệu | Công thức | Đơn vị | Nguồn chứng minh |
| --- | --- | --- | --- | --- |
| Cự ly phát (UE → mục tiêu) | $R_1(t)$ | $\|\mathbf{p}(t) - \mathbf{p}_{\text{UE}, u}\|_2$ | m | Gurung et al. (2026), *5G ISAC-Based UAV Detection...* (`arXiv:2608.05826`), Eq. (4) |
| Cự ly thu (mục tiêu → gNB) | $R_2(t)$ | $\|\mathbf{p}_{\text{gNB}} - \mathbf{p}(t)\|_2$ | m | Gurung et al. (2026), `arXiv:2608.05826`, Eq. (4) |
| Đường cơ sở (UE → gNB) | $L_u$ | $\|\mathbf{p}_{\text{gNB}} - \mathbf{p}_{\text{UE}, u}\|_2$ | m | Gurung et al. (2026), `arXiv:2608.05826`, Eq. (5)–(6) |
| Quãng đường hai trạm | $R_{\text{bi}}(t)$ | $R_1(t) + R_2(t)$ | m | Gurung et al. (2026), `arXiv:2608.05826`, Eq. (4) |
| Quãng đường thừa | $\Delta R_{\text{bi}}(t)$ | $R_1(t) + R_2(t) - L_u \ge 0$ | m | Gurung et al. (2026), `arXiv:2608.05826`, Eq. (5)–(6) |
| Độ trễ truyền sóng tuyệt đối | $\tau(t)$ | $\dfrac{R_{\text{bi}}(t)}{c} = \dfrac{R_1(t) + R_2(t)}{c}$ | s | Zhang et al. (2021), `doi:10.1109/JSTSP.2021.3113120`, Sec. II-A ($\tau_\ell = R_\ell / c$) |

**Quy ước quan trọng về $\tau$:**

- AirGuard dùng **độ trễ tuyệt đối** $\tau = R_{\text{bi}} / c$ (thống nhất với `bistatic_geometry()` trong `airguard.channel.geometry` và trường `Detection.r_bi` trong `airguard.types`).
- Nhờ vậy, sau IFFT theo trục tần số, đỉnh đường truyền thẳng (tương ứng $\mathbf{p} = \mathbf{p}_{\text{UE}, u} \Rightarrow R_1 = 0, R_2 = L_u$) nằm tại $R_{\text{bi}} = L_u$, và đỉnh echo UAV nằm trực tiếp tại $R_{\text{bi}} = R_1 + R_2$.
- Lưu ý đối chiếu tài liệu nền: Gurung et al. (2026, mục III-C) đồng bộ thời gian theo đường thẳng nên báo quãng đường thừa $\Delta R_{\text{bi}}$ rồi cộng lại $L_u$ trước EKF. Hai cách tương đương về hình học, chỉ sai khác hằng số biết trước $L_u$.

### Giá trị tính tay tham chiếu (ca kiểm thử #13)

Với $\mathbf{p}_{\text{UE}} = (0, 0, 2)\ \text{m}$, $\mathbf{p}_{\text{gNB}} = (240, 0, 25)\ \text{m}$, $\mathbf{p}_{\text{UAV}} = (160, 50, 120)\ \text{m}$:

- $R_1 = \sqrt{160^2 + 50^2 + 118^2} = \sqrt{42\,024} \approx 204{,}997\,561\ \text{m}$
- $R_2 = \sqrt{(-80)^2 + 50^2 + 95^2} = \sqrt{17\,925} \approx 133{,}884\,278\ \text{m}$
- $L = \sqrt{240^2 + 0^2 + 23^2} = \sqrt{58\,129} \approx 241{,}099\,565\ \text{m}$
- $R_{\text{bi}} = R_1 + R_2 \approx 338{,}881\,839\ \text{m}$
- $\Delta R_{\text{bi}} = R_{\text{bi}} - L \approx 97{,}782\,275\ \text{m}$
- $\tau = R_{\text{bi}} / c \approx 1{,}130\,388 \times 10^{-6}\ \text{s}$

---

## 3. Tốc độ biến thiên quãng đường và dịch tần Doppler $f_D$

Đặt hai vectơ đơn vị hướng từ UE và từ gNB tới mục tiêu:

$$
\hat{\mathbf{u}}_1(t) = \frac{\mathbf{p}(t) - \mathbf{p}_{\text{UE}, u}}{R_1(t)}, \qquad
\hat{\mathbf{u}}_2(t) = \frac{\mathbf{p}(t) - \mathbf{p}_{\text{gNB}}}{R_2(t)}.
$$

> *Nguồn:* Gurung et al. (2026), *5G ISAC-Based UAV Detection and 3-D Tracking Using UL-SRS* (`arXiv:2608.05826`), Eq. (7).

Đạo hàm $R_{\text{bi}}(t) = R_1(t) + R_2(t)$ theo thời gian cho tốc độ biến thiên quãng đường hai trạm và dịch tần Doppler theo quy ước radar chuẩn (mục tiêu tiến gần cho Doppler dương, mục tiêu đi xa cho Doppler âm):

$$
\dot{R}_{\text{bi}}(t) = \mathbf{v}(t) \cdot \bigl(\hat{\mathbf{u}}_1(t) + \hat{\mathbf{u}}_2(t)\bigr),
\qquad
f_D(t) = -\frac{\dot{R}_{\text{bi}}(t)}{\lambda} = -\frac{f_c}{c}\,\dot{R}_{\text{bi}}(t).
$$

> *Nguồn:* Gurung et al. (2026), *5G ISAC-Based UAV Detection and 3-D Tracking Using UL-SRS* (`arXiv:2608.05826`), Eq. (8)–(9); đối chiếu biểu thức sóng mang tổng quát trong Zhang et al. (2021), `doi:10.1109/JSTSP.2021.3113120`, Sec. II-A.

**Biên không chồng phổ Doppler (Nyquist):** với chu kỳ lấy mẫu chậm $T_{\text{SRS}}$ ($\text{PRF} = 1 / T_{\text{SRS}}$):

$$
|f_D| < \frac{1}{2 \, T_{\text{SRS}}} = 200\ \text{Hz}
\iff |\dot{R}_{\text{bi}}| < \frac{\lambda}{2 \, T_{\text{SRS}}} \approx 15{,}99\ \text{m/s}.
$$

> *Nguồn:* Sturm & Wiesbeck (2011), `doi:10.1109/JPROC.2011.2131110`, Sec. IV-C (tr. 1249, $|f_{D,\max}| = 1 / (2 T_{\text{OFDM}})$); Braun (2014), `doi:10.5445/IR/1000038892`, Sec. 3.2.2, Eq. (3.26) (quy đổi sang tổng vận tốc hai trạm $\dot{R}_{\text{bi}} = -\lambda f_D$).

Vì $\|\hat{\mathbf{u}}_1 + \hat{\mathbf{u}}_2\|_2 = 2\cos(\beta/2) \le 2$ (với $\beta$ là góc hai trạm tại UAV, Gurung et al. 2026, Eq. (8)), nên $|\dot{R}_{\text{bi}}| \le 2 \|\mathbf{v}\|_2$. Điều kiện đủ để **không chồng phổ với mọi hướng bay** là:

$$
\|\mathbf{v}\|_2 < \frac{\lambda}{4 \, T_{\text{SRS}}} \approx 7{,}99\ \text{m/s}.
$$

Khi $\mathbf{v}$ ngược hướng với $\hat{\mathbf{u}}_1 + \hat{\mathbf{u}}_2$ (bay tiến gần dọc trục hai trạm với góc hai trạm $\beta \to 0$) ở tốc độ $\|\mathbf{v}\|_2 = 8\ \text{m/s}$, $f_D = +2 \cdot 8 / \lambda \approx +200{,}1\ \text{Hz}$ đã vượt biên $+200\ \text{Hz}$ và chồng phổ sang phía âm (theo dõi tại #58); các kịch bản chuẩn nên giữ tốc độ có biên dự phòng (ví dụ $\le 7\ \text{m/s}$).

---

## 4. Pha theo tone $k$ và theo lần đo $m$

Với cấu hình SRS comb-2 ($K_{\text{TC}} = 2$, SCS $30\ \text{kHz}$), các tone SRS cách đều nhau $\Delta f_{\text{SRS}} = K_{\text{TC}} \cdot \text{SCS} = 60\ \text{kHz}$, chỉ số $k = 0, 1, \dots, K - 1$ (chốt $K = 1632$ theo ETSI TS 138 211 V18.6.0, Clause 6.4.1.4.3 & Table 6.4.1.4.3-1; xem ADR 0001 / #23).

Tại tần số sóng mang cơ sở $f_c + k\,\Delta f_{\text{SRS}}$, một đường truyền có độ trễ $\tau(t_m)$ tạo hệ số pha:

$$
\exp\bigl(-j 2\pi (f_c + k\,\Delta f_{\text{SRS}})\,\tau(t_m)\bigr)
= \underbrace{e^{-j 2\pi f_c \tau(t_0)}}_{\text{pha ban đầu}}
  \cdot \underbrace{e^{-j 2\pi \frac{R_{\text{bi}}(t_m) - R_{\text{bi}}(t_0)}{\lambda}}}_{\text{pha Doppler (thời gian chậm)}}
  \cdot \underbrace{e^{-j 2\pi k\,\Delta f_{\text{SRS}}\,\tau(t_m)}}_{\text{pha trễ (trục tần số)}}.
$$

> *Nguồn:* Sturm & Wiesbeck (2011), `doi:10.1109/JPROC.2011.2131110`, Eq. (15)–(22); Zhang et al. (2021), `doi:10.1109/JSTSP.2021.3113120`, Eq. (2); Braun (2014), `doi:10.5445/IR/1000038892`, Eq. (3.38).

- **Ý nghĩa tích hợp trong `simulate()`:**
  - Dùng trực tiếp hiệu $R_{\text{bi}}(t_m) - R_{\text{bi}}(t_0)$ trên sóng mang và $\tau(t_m)$ trên trục tone đảm bảo **không tính trùng Doppler**, đồng thời phản ánh đúng dịch chuyển nhỏ của vị trí UAV trong suốt 320 ms của một CPI.
  - Pha ban đầu $e^{-j 2\pi f_c \tau(t_0)}$ của echo UAV được gộp vào biến phức Swerling I $\beta_u$ (pha phân bố đều trên $[0, 2\pi)$). Với đường thẳng và phản xạ tĩnh ($R_{\text{bi}}$ không đổi theo $m$), giữ nguyên pha $e^{-j 2\pi R_{\text{bi}} / \lambda}$ cố định theo $m$.
- **Xấp xỉ vận tốc không đổi trong 1 CPI** (cơ sở cho FFT 2D trong `dsp.range_doppler()`): khi $R_{\text{bi}}(t_m) \approx R_{\text{bi}}(t_0) + \dot{R}_{\text{bi}} \, m T_{\text{SRS}}$ và độ dịch quãng đường trong một CPI $|\dot{R}_{\text{bi}}| T_{\text{CPI}}$ đủ nhỏ:

$$
e^{-j 2\pi \frac{R_{\text{bi}}(t_m) - R_{\text{bi}}(t_0)}{\lambda}} \approx e^{+j 2\pi f_D m T_{\text{SRS}}}, \qquad
e^{-j 2\pi k\,\Delta f_{\text{SRS}}\,\tau(t_m)} \approx e^{-j 2\pi k\,\Delta f_{\text{SRS}}\,\tau(t_{\text{mid}})}.
$$

> *Nguồn:* Sturm & Wiesbeck (2011), `doi:10.1109/JPROC.2011.2131110`, Eq. (21)–(26) (tính trực giao giữa pha cự ly theo $k$ và pha Doppler theo $m$); Braun (2014), `doi:10.5445/IR/1000038892`, Eq. (3.30)–(3.33) & (3.50)–(3.51); Gurung et al. (2026), `arXiv:2608.05826`, Eq. (10).

Do đó:
- **IFFT theo $k$** ($\propto \sum_k (\cdot)\,e^{+j 2\pi n k / N_r}$) hội tụ đỉnh tại ô $n \approx N_r \, \Delta f_{\text{SRS}} \, \tau \iff R_{\text{bi}} = \dfrac{n\,c}{N_r\,\Delta f_{\text{SRS}}}$.
- **FFT theo $m$** ($\propto \sum_m (\cdot)\,e^{-j 2\pi \ell m / N_d}$) hội tụ đỉnh tại tần số $f_D = \dfrac{\ell}{N_d\,T_{\text{SRS}}}$ (với $\ell$ dịch tâm bằng `fftshift` vào $[-\lfloor N_d/2 \rfloor, \lceil N_d/2 \rceil - 1]$).

---

## 5. Steering vector mảng anten ULA tại gNB

gNB dùng mảng tuyến tính đều (ULA) gồm $N = 4$ phần tử đẳng hướng đặt dọc theo vectơ đơn vị trục mảng $\hat{\mathbf{e}}_{\text{axis}} = \mathbf{a}_{\text{axis}} / \|\mathbf{a}_{\text{axis}}\|_2$ (`channel.antenna_axis`, mặc định `[0, 1, 0]` — dọc hướng Bắc $+y$), khoảng cách giữa hai phần tử kề nhau là $d = \eta\,\lambda$ với $\eta = d/\lambda = 0{,}5$ (`channel.antenna_spacing_wavelengths`).

Với một nguồn sóng (UE, phản xạ tĩnh hoặc UAV) ở vị trí $\mathbf{p}$ trong trường xa so với khẩu độ $1{,}5\lambda \approx 12\ \text{cm}$:

$$
\sin\theta = \frac{(\mathbf{p} - \mathbf{p}_{\text{gNB}}) \cdot \hat{\mathbf{e}}_{\text{axis}}}{\|\mathbf{p} - \mathbf{p}_{\text{gNB}}\|_2},
\qquad \theta \in \left[-\frac{\pi}{2}, +\frac{\pi}{2}\right],
$$

$$
[\mathbf{a}(\theta)]_n = \exp\bigl(j 2\pi \eta \, n \sin\theta\bigr)
\;\xrightarrow{\;\eta = 0{,}5\;}\;
\exp\bigl(j \pi n \sin\theta\bigr), \qquad n = 0, \dots, N - 1.
$$

> *Nguồn:* Zhang et al. (2021), `doi:10.1109/JSTSP.2021.3113120`, Sec. II-A ($\mathbf{a}(M, \alpha) = [1, e^{j2\pi(d/\lambda)\sin\alpha}, \dots, e^{j(M-1)2\pi(d/\lambda)\sin\alpha}]^T$); Gurung et al. (2026), `arXiv:2608.05826`, Sec. III-A Eq. (1) & Sec. V-D Eq. (24).

- $\theta$ là góc nón quanh trục mảng, nên $\theta = 0$ ứng với **cả mặt phẳng vuông góc trục mảng** (gồm hướng Đông $+x$, Tây $-x$ và hướng lên $+z$, vì phần tử anten đẳng hướng không có boresight đơn hướng); $\theta > 0$ khi nguồn lệch về phía $+\hat{\mathbf{e}}_{\text{axis}}$. Nhóm giả định UAV nằm trong nửa không gian $x > 0$ (xem mục 7.1, điểm 4); giả định này chỉ áp cho UAV, không áp cho UE (chẳng hạn UE0 ở $(-240, 0, 2)\ \text{m}$ nằm ở nửa $x < 0$).
- Độ lệch pha giữa hai phần tử liền kề là $\Delta\phi = \arg\bigl(a_{n+1} a_n^*\bigr) = 2\pi \eta \sin\theta = \pi \sin\theta$, không bị nhập nhằng trên miền $\theta \in (-\pi/2, \pi/2)$ khi $\eta \le 0{,}5$ (riêng với $\eta = 0{,}5$, hai điểm endfire $\theta = \pm\pi/2$ cho cùng lệch pha $\Delta\phi = \pm\pi$), khớp với bộ ước lượng góc giao thoa đơn mẫu ở Sprint 2 và trường `Detection.theta` trong `airguard.types`.

---

## 6. Mô hình biên độ đơn giản hóa và phương trình kênh tổng

Theo giả định A4 của đề cương, thay vì tính quỹ đường truyền chi tiết (công suất phát, tổn hao không gian tự do $1/(R_1^2 R_2^2)$, hệ số khuếch đại anten), biên độ echo được tham số hóa trực tiếp theo tỉ số tín hiệu trên nhiễu trước tích lũy $\text{SNR}_{\text{dB}}$ (`channel.snr_db`, quét trong $[-30, 0]\ \text{dB}$):

1. **Nhiễu nhiệt AWGN chuẩn hóa đơn vị:**
   $$
   w[u, n, k, m] \stackrel{\text{i.i.d.}}{\sim} \mathcal{CN}(0, 1), \qquad \mathbb{E}\bigl[|w|^2\bigr] = 1,
   $$
   tạo bằng `rng` (`numpy.random.Generator`) truyền vào hàm (*Nguồn:* Gurung et al. 2026, `arXiv:2608.05826`, Eq. (2)).
2. **Biên độ chuẩn của echo UAV (mô hình tán xạ Swerling I, giả định A2):**
   $$
   A_{\text{echo}} = 10^{\text{SNR}_{\text{dB}} / 20}, \qquad
   \beta_u \sim \mathcal{CN}\bigl(0, A_{\text{echo}}^2\bigr), \qquad
   \mathbb{E}\bigl[|\beta_u|^2\bigr] = 10^{\text{SNR}_{\text{dB}}/10},
   $$
   cố định trong suốt một CPI và độc lập giữa các CPI cũng như giữa các UE (*Nguồn:* định nghĩa SNR đầu vào ma trận kênh $F$ trong Braun 2014, `doi:10.5445/IR/1000038892`, Eq. (3.38)–(3.39), kết hợp mô hình thăng giáng biên độ Swerling I trong đề cương mục 6.2 & 7.3).
3. **Đường truyền thẳng (UE $u$ → gNB):** mạnh hơn echo theo `direct_to_echo_db` ($\text{DTE}_{\text{dB}}$):
   $$
   A_{\text{dir}} = A_{\text{echo}} \cdot 10^{\text{DTE}_{\text{dB}} / 20}, \qquad
   \alpha_{\text{dir}, u} = A_{\text{dir}} \, e^{-j 2\pi L_u / \lambda}.
   $$
4. **Các điểm phản xạ tĩnh** ($\ell = 0, \dots, L_{\text{ref}}-1$): mỗi điểm có tỉ lệ công suất so với echo `to_echo_db` ($\text{CTE}_{\ell, \text{dB}}$):
   $$
   A_{\text{ref}, \ell} = A_{\text{echo}} \cdot 10^{\text{CTE}_{\ell, \text{dB}} / 20}, \qquad
   \alpha_{\text{ref}, u, \ell} = A_{\text{ref}, \ell} \, e^{-j 2\pi R_{\text{bi}, u, \ell} / \lambda}.
   $$

### Kênh tổng $H[u, n, k, m]$

Mảng phức đầu ra của `simulate(cfg, rng, t_start)` có shape `(U, N, K, M)` (`complex128`):

$$
H[u, n, k, m]
= H_{\text{static}}[u, n, k]
+ H_{\text{echo}}[u, n, k, m]
+ w[u, n, k, m],
$$

trong đó thành phần tĩnh không phụ thuộc $m$ (hạng 1 theo trục thời gian chậm trên từng anten):

$$
H_{\text{static}}[u, n, k]
= \alpha_{\text{dir}, u}\,[\mathbf{a}(\theta_{\text{UE}, u})]_n\,e^{-j 2\pi k \Delta f_{\text{SRS}} \tau_{\text{dir}, u}}
+ \sum_{\ell=0}^{L_{\text{ref}}-1}
  \alpha_{\text{ref}, u, \ell}\,[\mathbf{a}(\theta_{\text{ref}, \ell})]_n\,e^{-j 2\pi k \Delta f_{\text{SRS}} \tau_{\text{ref}, u, \ell}},
$$

và thành phần echo từ UAV chuyển động:

$$
H_{\text{echo}}[u, n, k, m]
= \beta_u \, e^{-j 2\pi \frac{R_{\text{bi}, u}(t_m) - R_{\text{bi}, u}(t_0)}{\lambda}}
  \,[\mathbf{a}(\theta_{\text{UAV}}(t_m))]_n
  \,e^{-j 2\pi k \Delta f_{\text{SRS}} \tau_{\text{UAV}, u}(t_m)}.
$$

> *Nguồn:* tổng hợp mô hình kênh đa đường OFDM-ULA trong Zhang et al. (2021), `doi:10.1109/JSTSP.2021.3113120`, Eq. (2); phân tách đường thẳng, phản xạ tĩnh và echo UAV theo Gurung et al. (2026), `arXiv:2608.05826`, Sec. III-B Eq. (2) & Sec. V-B (không gian con tĩnh hạng thấp để triệt bằng SVD).

---

## 7. Bảng độ phân giải và giới hạn (hồ sơ VN 100 MHz)

| Chỉ số | Công thức | Giá trị ($K = 1632, M = 128, T_{\text{SRS}} = 2{,}5\ \text{ms}$) | Nguồn chứng minh |
| --- | --- | --- | --- |
| Khẩu độ SRS chiếm dụng $B_{\text{SRS}}$ | $(K - 1)\,\Delta f_{\text{SRS}}$ | $97{,}86\ \text{MHz}$ | Gurung et al. (2026), `arXiv:2608.05826`, Sec. III-C (tr. 5) |
| Độ phân giải quãng đường hai trạm $\Delta R_{\text{bi}}$ | $c / B_{\text{SRS}}$ | $\approx 3{,}06\ \text{m}$ | Gurung et al. (2026), `arXiv:2608.05826`, Eq. (11) (không chia 2 cho tổng đường hai trạm) |
| Quãng đường không nhập nhằng $R_{\max}$ | $c / \Delta f_{\text{SRS}}$ | $\approx 4\,996{,}5\ \text{m}$ | Braun (2014), `doi:10.5445/IR/1000038892`, Eq. (3.25) ($\tau\Delta f < 1$) |
| Độ phân giải Doppler $\Delta f_D$ | $1 / T_{\text{CPI}}$ | $3{,}125\ \text{Hz}$ | Braun (2014), `doi:10.5445/IR/1000038892`, Eq. (3.51) |
| Độ phân giải tốc độ hai trạm $\Delta \dot{R}_{\text{bi}}$ | $\lambda / T_{\text{CPI}}$ | $\approx 0{,}250\ \text{m/s}$ | Gurung et al. (2026), `arXiv:2608.05826`, Eq. (12) |
| Biên Doppler không nhập nhằng $f_{D,\max}$ | $\pm 1 / (2 T_{\text{SRS}})$ | $\pm 200\ \text{Hz}$ ($|\dot{R}_{\text{bi}}| < 15{,}99\ \text{m/s}$) | Sturm & Wiesbeck (2011), `doi:10.1109/JPROC.2011.2131110`, Sec. IV-C; Braun (2014), Eq. (3.26) |
| Tăng ích xử lý tích lũy kết hợp (cửa sổ chữ nhật) | $10\log_{10}(K M)$ | $\approx 53{,}2\ \text{dB}$ (mỗi anten) | Sturm & Wiesbeck (2011), `doi:10.1109/JPROC.2011.2131110`, Eq. (27); Braun (2014), Eq. (3.37), (3.41) |

### 7.1. Giả định và giới hạn vật lý của mô hình kênh

1. **Giới hạn Cyclic Prefix (CP) 5G NR và giả định bỏ qua ISI:** Tại $\mu = 1$ (SCS $30\ \text{kHz}$), chuẩn `ETSI TS 138 211 V18.6.0` (Bảng `4.2-1`, tr. 13) chỉ hỗ trợ Normal CP với độ dài $T_{\text{CP}} = 144 / (2048 \times 30\ \text{kHz}) \approx 2{,}34\ \mu\text{s}$, tương ứng quãng đường thừa hai trạm không phát sinh nhiễu liên ký tự (ISI) tối đa là $\Delta R_{\text{CP}} = c\,T_{\text{CP}} \approx 702{,}64\ \text{m}$ (*Nguồn:* Gurung et al. 2026, `arXiv:2608.05826`, Sec. III-B; Ozturk & Goken 2025, `arXiv:2505.12166`, Sec. I). Cần phân biệt rạch ròi giới hạn CP này với biên nhập nhằng quãng đường theo khoảng cách tone $R_{\max} = c / \Delta f_{\text{SRS}} \approx 4\,996{,}5\ \text{m}$. Khi quỹ đạo UAV có $\Delta R_{\text{bi}} > 702{,}64\ \text{m}$ (chẳng hạn các kịch bản S1–S4 có $\Delta R_{\text{bi}}$ trong khoảng $0{,}7\text{–}3{,}5\ \text{km}$, gần như luôn vượt giới hạn CP nhưng nằm dưới $R_{\max}$), mô hình kênh miền tần số $H[u, n, k, m]$ hiện tại giả định không có ISI/ICI (tương đương giả định sử dụng cơ chế thu cửa sổ trượt vượt giới hạn CP như đề xuất trong Ozturk & Goken 2025).
2. **Dịch chuyển ô cự ly trong một CPI (Range Cell Migration — RCM):** Với $T_{\text{CPI}} = 320\ \text{ms}$ và $\Delta R_{\text{bi}} \approx 3{,}06\ \text{m}$, UAV bay hướng tâm ở tốc độ $7\ \text{m/s}$ làm quãng đường hai trạm thay đổi $|\dot{R}_{\text{bi}}|\,T_{\text{CPI}} \approx 4{,}48\ \text{m} \approx 1{,}46$ ô cự ly (vượt nhẹ điều kiện trực giao $< 1$ ô của Sturm & Wiesbeck 2011, `doi:10.1109/JPROC.2011.2131110`, Sec. IV-B, tr. 1247). Vì `simulate()` sử dụng $\tau(t_m)$ biến thiên chính xác theo từng lần phát $m$, hiện tượng RCM được mô hình hóa trung thực, làm năng lượng đỉnh trải nhẹ qua 1–2 ô cự ly và tách sang nhiều hơn một vectơ suy biến ở SNR cao.
3. **Hạng không gian con nhiễu tĩnh ($H_{\text{static}}$) và hệ quả đối với thí nghiệm SVD (E2):** Do đường truyền thẳng và toàn bộ $L_{\text{ref}}$ điểm phản xạ tĩnh trong bộ mô phỏng đều bất biến tuyệt đối theo trục thời gian chậm $m$ (thành phần DC lý tưởng), ma trận $H_{\text{static}}[u, n, :, :]$ có **hạng đại số đúng bằng 1** trên từng anten (nên phép trừ trung bình theo $m$ khử chính xác nền tĩnh của mô hình). Khử không gian con SVD hạng $r = 1$ loại thành phần trội nhất — gần bằng phần tĩnh kèm một phần nhỏ hình chiếu của echo và nhiễu khi nền tĩnh áp đảo; ngược lại, khử hạng $r \ge 2$ ở vùng SNR cao có thể cắt trực tiếp vào năng lượng echo UAV (hiện tượng over-deflation đã được ghi nhận trong Gurung et al. 2026, `arXiv:2608.05826`, Sec. V-B, tr. 8). Vì nền tĩnh trong mô phỏng là hằng số lý tưởng theo $m$, kết quả về hạng SVD ở thí nghiệm E2 sẽ lạc quan hơn so với nền thực tế (cây cối, vật thể rung).
4. **Góc nón 3D và nhập nhằng gương của mảng ULA 1D:** Biểu thức $\sin\theta = \frac{(\mathbf{p} - \mathbf{p}_{\text{gNB}})\cdot \hat{\mathbf{e}}_{\text{axis}}}{\|\mathbf{p} - \mathbf{p}_{\text{gNB}}\|_2} = \cos\phi_{\text{el}}\sin\theta_{\text{az}}$ là **góc nón 3D** do mảng ULA 1D đo được, không đồng nhất với góc phương vị phẳng 2D $\operatorname{atan2}(\Delta y, \Delta x)$ khi UAV ở độ cao lớn. Do đó, mô hình đo $h(\mathbf{x})$ của Gauss–Newton và EKF ở Sprint 3 bắt buộc dùng đúng biểu thức góc nón 3D này. Đồng thời, mảng ULA 1D đẳng hướng có đối xứng gương qua trục mảng (`+x` và `-x` cho cùng $\sin\theta$), nên nhóm giả định **vị trí UAV** nằm trong nửa không gian $x > 0$ ($\theta \in [-\pi/2, +\pi/2]$, khớp Gurung et al. 2026, Sec. III-A) — đây là giả định về vị trí mục tiêu chứ không phải thuộc tính hướng của mảng, và không áp cho các UE cố định (ví dụ UE0 nằm ở $x < 0$).

### 7.2. Quỹ đường truyền, tầm phát hiện và vùng phủ

Phần này trả lời "UAV cách bao xa thì còn phát hiện được" (#119). Phần này **tách khỏi `simulate()`**: bộ sinh kênh vẫn dùng SNR đặt sẵn theo giả định A4 (mục 6). Hiện thực ở `airguard.channel.link_budget`, thông số ở `channel.link_budget` trong [config/base.yaml](../../config/base.yaml).

**SNR của echo trên mỗi mẫu**, theo phương trình radar hai trạm, công suất phát chia đều cho $K$ tone:

$$
\text{SNR}_{\text{mẫu}}(\mathbf{p})
= \frac{P_t}{K} \cdot
\frac{G_t \, G_r \, \lambda^2 \, \sigma}{(4\pi)^3 \, R_1^2(\mathbf{p}) \, R_2^2(\mathbf{p})} \cdot
\frac{1}{k_B \, T_0 \, \Delta f_{\text{SCS}} \, F}.
$$

> *Nguồn:* Bomfin & Chafii (2024), `arXiv:2410.07667`, Eq. (59) với số mũ suy hao $\eta = 2$ (không gian tự do); nhiễu nhiệt $k_B T_0 B$ kèm hệ số nhiễu theo Gurung et al. (2026), `arXiv:2608.05826`, Sec. VI-B. Việc chia $P_t$ cho $K$ tone và lấy $B = \Delta f_{\text{SCS}}$ là suy ra cho từng mẫu $H[k, m]$.

**Tầm phát hiện** theo trung bình nhân $\bar R = \sqrt{R_1 R_2}$, khi SNR sau tích lũy $K M \cdot \text{SNR}_{\text{mẫu}}$ vừa đạt ngưỡng $\text{SNR}_{\min}$ ($K$ triệt tiêu):

$$
\bar R_{\max} = \left[
\frac{P_t \, M \, G_t \, G_r \, \lambda^2 \, \sigma}
{(4\pi)^3 \, k_B \, T_0 \, \Delta f_{\text{SCS}} \, F \, \text{SNR}_{\min}}
\right]^{1/4}.
$$

**Vùng phủ** là giao của các miền Cassini của từng UE, vì định vị 3D cần đủ các UE:

$$
\mathcal{V} = \bigcap_{u=0}^{U-1} \left\{ \mathbf{p} : \sqrt{R_{1,u}(\mathbf{p}) \, R_2(\mathbf{p})} \le \bar R_{\max} \right\}.
$$

> *Nguồn:* đường đồng mức SNR là hình Cassini theo Bomfin & Chafii (2024), `arXiv:2410.07667`, Sec. VII-C và Phụ lục C, Eq. (65).

| Ký hiệu | Ý nghĩa | Giá trị *(tạm)* | Căn cứ |
| --- | --- | --- | --- |
| $P_t$ | Công suất phát của UE | $23\ \text{dBm}$ | Gurung et al. (2026), `arXiv:2608.05826` |
| $G_t$ | Độ lợi anten UE | $0\ \text{dBi}$ | Giả định |
| $G_r$ | Độ lợi một phần tử anten gNB | $8\ \text{dBi}$ | Giả định |
| $\sigma$ | RCS của UAV nhỏ | $-20\ \text{dBsm}$ | Cận dưới của dải $-20$ đến $-10\ \text{dBsm}$ trong Gurung et al. (2026) |
| $F$ | Hệ số nhiễu máy thu gNB | $5\ \text{dB}$ | Gurung et al. (2026), `arXiv:2608.05826`, Table IV |
| $T_0$ | Nhiệt độ chuẩn | $290\ \text{K}$ | Quy ước |
| $\text{SNR}_{\min}$ | Ngưỡng SNR sau tích lũy | $23{,}1\ \text{dB}$ | Mức cho $P_D = 0{,}9$ trong Gurung et al. (2026); thay bằng kết quả E1 khi có |

Kết quả với các giá trị trên (tính từ công thức, **không phải kết quả đo**):

| $\sigma$ | $\bar R_{\max}$ | Diện tích phủ bởi cả hai UE ở độ cao 60 m | Ở độ cao 100 m |
| --- | --- | --- | --- |
| $-20\ \text{dBsm}$ | $\approx 90\ \text{m}$ | $0$ | $0$ |
| $-10\ \text{dBsm}$ | $\approx 161\ \text{m}$ | $\approx 0{,}024\ \text{km}^2$ | $\approx 0{,}010\ \text{km}^2$ |

**Giới hạn:** chưa xét che khuất, đa đường, giới hạn CP (mục 7.1), vùng mù Doppler khi UAV bay chậm, suy hao do cửa sổ Hann và khử nền SVD; các yếu tố này làm tầm ngắn hơn. Công thức tính cho một anten, chưa cộng độ lợi khi gộp 4 anten (tối đa khoảng $6\ \text{dB}$, tức tầm dài hơn tối đa $1{,}41$ lần).

---

## 8. Tài liệu tham chiếu và đối chiếu với mã nguồn

- **ETSI TS 138 211 V18.6.0 (2025-04)** (= 3GPP TS 38.211 Rel-18), Table 4.2-1 (numerology và CP), Clause 6.4.1.4 & Table 6.4.1.4.3-1 (cấu trúc lưới SRS, comb-2).
- **C. Sturm & W. Wiesbeck (2011)**, *Waveform Design and Signal Processing Aspects for Fusion of Wireless Communications and Radar Sensing*, Proc. IEEE, Vol. 99, No. 7, pp. 1236–1259, `doi:10.1109/JPROC.2011.2131110`.
- **K. M. Braun (2014)**, *OFDM Radar Algorithms in Mobile Communication Networks*, KIT, Band 31, `doi:10.5445/IR/1000038892`.
- **J. A. Zhang et al. (2021)**, *An Overview of Signal Processing Techniques for Joint Communication and Radar Sensing*, IEEE JSTSP, Vol. 15, No. 6, pp. 1295–1315, `doi:10.1109/JSTSP.2021.3113120`.
- **C. Ozturk & C. Goken (2025)**, *OFDM Based Bistatic Integrated Sensing and Communication: Sensing Beyond CP Limit*, IEEE MILCOM 2025 (`arXiv:2505.12166`).
- **R. Bomfin & M. Chafii (2024)**, *Unique Word-Based Frame Design for Bistatic Integrated Sensing and Communication* (`arXiv:2410.07667`).
- **A. K. Gurung, S. K. Sathananthan & S. R. Pokhrel (2026)**, *5G ISAC-Based UAV Detection and 3-D Tracking Using Uplink Sounding Reference Signals on an End-to-End O-RAN Simulation Testbed*, `arXiv:2608.05826`.
- **Đối chiếu mã nguồn:** khớp quy ước ký hiệu và công thức với `airguard.channel.geometry` (#45), `airguard.channel.simulate` (#48, #50), và `airguard.types` (#55).
