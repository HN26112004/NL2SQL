# Schema Hospital NL2SQL

Bản schema này giữ đúng 21 bảng theo hướng đã chốt cho đồ án, nhưng seed data được làm lại để liên kết chặt hơn. `benh_nhan` là bảng trục chính với 30 bệnh nhân. Mỗi bệnh nhân có 1 lịch hẹn đã khám, 1 phiếu khám, 1 bản ghi sinh hiệu, 1 chẩn đoán, 1 đơn thuốc và 1 hóa đơn.

## Các nhóm bảng

1. Tổ chức bệnh viện: `khoa_phong`, `phong_kham`, `chuyen_khoa`
2. Nhân sự: `bac_si`, `nhan_vien`
3. Bệnh nhân và bảo hiểm: `benh_nhan`, `cong_ty_bao_hiem`, `bao_hiem_benh_nhan`
4. Khám bệnh: `lich_hen_kham`, `phieu_kham`, `sinh_hieu`, `chan_doan`
5. Dịch vụ, xét nghiệm, thuốc: `dich_vu_y_te`, `chi_dinh_dich_vu`, `ket_qua_xet_nghiem`, `thuoc`, `don_thuoc`, `chi_tiet_don_thuoc`
6. Viện phí, thanh toán: `hoa_don`, `chi_tiet_hoa_don`, `thanh_toan`

## Điều chỉnh theo yêu cầu mới

- Bỏ cột `khu_vuc_truoc_sap_xep` trong bảng `benh_nhan`.
- `dia_chi_chi_tiet` chỉ lưu số nhà/ngõ/tổ/thôn, không lặp lại phường/xã/tỉnh/thành.
- Bỏ `quan_huyen` để phù hợp mô hình hành chính hiện hành hai cấp.
- Bảng `lich_hen_kham` có `kenh_dat_lich`, `nguoi_dat_lich`, `so_dien_thoai_nguoi_dat`; không có cột quan hệ.
- Bảng `hoa_don` tách rõ tiền bảo hiểm dự kiến/duyệt/đã thanh toán/từ chối, tiền bệnh nhân phải trả/đã trả/còn lại.

## Phân bố bệnh nhân

- 10 bệnh nhân tại `Thành phố Hà Nội`.
- 10 bệnh nhân tại `Tỉnh Hưng Yên`, dùng các phường/xã thuộc khu vực Thái Bình trước sắp xếp như `Phường Thái Bình`, `Xã Thái Thụy`, `Xã Tiền Hải`, ... Không tạo cột riêng cho khu vực trước sắp xếp.
- 5 bệnh nhân tại `Thành phố Hải Phòng`.
- 5 bệnh nhân tại `Tỉnh Bắc Ninh`.

Để câu hỏi tự nhiên kiểu "bệnh nhân ở Thái Bình" vẫn hoạt động, `configs/domain_lexicon.json` có `location_aliases.thai_binh`, ánh xạ sang `Tỉnh Hưng Yên` + danh sách phường/xã khu vực Thái Bình cũ.
