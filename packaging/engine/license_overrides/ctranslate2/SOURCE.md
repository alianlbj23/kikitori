# CTranslate2 4.9.1 授權與內含元件（補充檔）

`ctranslate2` 的 wheel 沒有附授權檔，`build.py` 打包時從這個目錄補上（輸出到
`THIRD_PARTY_LICENSES/ctranslate2-4.9.1/upstream/`）。所有檔案都是原文，未修改；
取得日期 2026-11-05，2026-12-02 依 4.9.1 重新核對（見文末）。

| 檔案 | 元件 | 授權 | 來源 |
|---|---|---|---|
| `LICENSE` | CTranslate2 | MIT | <https://github.com/OpenNMT/CTranslate2/blob/v4.9.1/LICENSE> |
| `third_party/cpu_features/LICENSE` | cpu_features（靜態連結） | Apache-2.0 | google/cpu_features @ `8a494eb1e158ec2050e5f699a504fbc9b896a43b`（CTranslate2 v4.9.1 的 submodule） |
| `third_party/spdlog/LICENSE` | spdlog（靜態連結） | MIT | gabime/spdlog @ `76fb40d95455f249bd70824ecfcae7a8f0930fa3` |
| `third_party/ruy/LICENSE` | ruy（macOS／ARM 版） | Apache-2.0 | google/ruy @ `363f252289fb7a1fba1703d99196524698cb884d` |
| `third_party/cccl/LICENSE` | Thrust／CUB（CUDA 程式碼） | Apache-2.0 WITH LLVM-exception 等 | NVIDIA/cccl @ `b5fe509fd11a925f90d6495176707cc1184eed9d` |
| `third_party/cutlass/LICENSE.txt` | CUTLASS（CUDA 程式碼） | BSD-3-Clause | NVIDIA/cutlass @ `bbe579a9e3beb6ea6626d9227ec32d0dae119a49` |
| `third_party/bs_thread_pool/LICENSE.txt` | BS::thread_pool 5.1.0 | MIT | bshoshany/thread-pool @ `v5.1.0` |
| `third_party/avx_mathfun/LICENSE-header.txt` | avx_mathfun.h | MIT + zlib | CTranslate2 v4.9.1 `third_party/avx_mathfun.h` 檔頭 |
| `third_party/avx512_mathfun/*` | avx512_mathfun.h（SIMD_Utils） | BSD-2-Clause | 檔頭 + JishinMaster/simd_utils `LICENSE` |
| `third_party/neon_mathfun/LICENSE-header.txt` | neon_mathfun.h | zlib | CTranslate2 v4.9.1 `third_party/neon_mathfun.h` 檔頭 |
| `third_party/onednn/*` | oneDNN 3.1.1（靜態連結，Windows／Linux x86-64） | Apache-2.0 | oneapi-src/oneDNN @ `v3.1.1`：`LICENSE`、`THIRD-PARTY-PROGRAMS` |
| `third_party/intel_onemkl/LICENSE.txt` | Intel oneMKL（靜態連結，Windows／Linux x86-64） | Intel Simplified Software License（2022-10） | PyPI `mkl==2025.3.0` wheel 的 `LICENSE.txt` |
| `third_party/intel_openmp/*` | Intel OpenMP 執行環境 `libiomp5md.dll`（Windows wheel 內附，檔案版本 20250910 = oneAPI 2025.3） | Intel End User License Agreement for Developer Tools（2024-08），其中的 Redistributables 條款 | PyPI `intel-openmp==2025.3.0` wheel 的 `LICENSE.txt` 與 `third-party-programs.txt` |
| `third_party/libgomp/*` | GNU OpenMP `libgomp`（Linux wheel 內附；x86-64 wheel 的 auditwheel SBOM 記為 AlmaLinux 8 的 `libgomp 8.5.0-28.el8_10`） | GPL-3.0 WITH GCC-exception-3.1 | gcc-mirror/gcc @ `releases/gcc-14.2.0`：`COPYING3`、`COPYING.RUNTIME`（GPLv3 與 GCC Runtime Library Exception 3.1 的全文，GCC 4.4 起未改，與 8.5.0 相同） |

依平台實際打包的部分不同：Windows 有 oneMKL、oneDNN、Intel OpenMP；Linux x86-64 有
oneMKL、oneDNN、libgomp；macOS arm64 只有 Apple Accelerate、Metal（4.9 起的 MPS，都是系統框架）與 ruy。
為了簡單，三個平台都附上全部文字。

CTranslate2 Windows wheel 內附的 `cudnn64_9.dll`（NVIDIA cuDNN 載入器）**不打包**：
Whisper 用不到 cuDNN（`docs/specs/asr.md`），規則見 `packaging/engine/policy.py`。

更新 CTranslate2 版本時，重新核對 submodule commit 與 wheel 內附的二進位元件並更新本表。

## 4.9.1 核對紀錄（2026-12-02）

- `third_party/` 的 submodule 與單檔（GitHub API `repos/OpenNMT/CTranslate2/contents/third_party?ref=v4.9.1`）：
  cpu_features `8a494eb`、spdlog `76fb40d`、ruy `363f252`、thrust（cccl）`b5fe509`、cutlass `bbe579a`，
  與 v4.8.5 完全相同；`BS_thread_pool.hpp`、`avx_mathfun.h`、`avx512_mathfun.h`、`neon_mathfun.h` 的 blob 也相同，
  `LICENSE` 的 blob（`aaa6a32`）與本目錄的檔案一致。cxxopts、googletest 只用於 CLI 與測試，不在 wheel 裡。
- 建置腳本（`python/tools/`）：4.9.1 拆出 `install_mkl.sh`／`build_onednn.sh`／`build_openmpi.sh`，版本不變——
  oneMKL 2025.3、oneDNN 3.1.1（靜態）、Open MPI 4.1.6（Linux 的 tensor parallel，4.8.5 已有）；Windows 仍是
  oneAPI Base Toolkit 2025.3.0。macOS arm64 新增 `WITH_MPS=ON`（Metal，系統框架），其餘不變。
- wheel 內附的二進位元件（cp312）：Windows `ctranslate2.dll`、`libiomp5md.dll`（檔案版本 20250910，不變）、
  `cudnn64_9.dll`（不打包）；Linux x86-64 `ctranslate2.libs/` 只有 `libctranslate2` 與 `libgomp`（沒有 libmpi、
  沒有 NCCL）；macOS arm64 `.dylibs/` 只有 `libctranslate2`。所以本表的元件與授權文字都不必增減。
