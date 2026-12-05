BAO CAO THUC NGHIEM SALB3PM - CHI NGAN SACH DANH NGHIA 36 GIAY
Cap nhat: 2026-11-29

Nguon: bon tep matrix_1993_36s.csv, matrix_1993_36s_2.csv,
matrix_2013_36s.csv, matrix_2013_36s_2.csv trong experiments/.
Khong doc hay tron cac nguon ngan sach khac hoac smoke test.

Tao lai bang va hinh, tu thu muc goc repository:
    python scripts/summarize_report_36s.py
Can Python voi matplotlib va cnsplots 0.8.0 cung cac phu thuoc do hoa.
Neu dung cac phu thuoc cuc bo, script cung tim trong tmp/report_deps/.
Script khong chay solver va khong sua cac CSV goc.

Bien dich tu thu muc docs/:
    xelatex -interaction=nonstopmode -halt-on-error report_power_peaks.tex
Chay lai den khi cac tham chieu va do rong longtable on dinh (thuong 2 lan).
Can XeLaTeX, Elsevier CAS (cas-sc) va cac font Times New Roman, Arial, Consolas.
Giu thu muc report_36s/ canh tep report_power_peaks.tex khi sao chep tai lieu.

Y nghia du lieu:
- summary.csv: 12 nhom (2 tap x 3 phuong phap x 2 ma hoa).
  Moi nhom co 2 lan quan sat tren cung cac instance.
- per_instance.csv: 1380 dong = 230 instance x 6 cau hinh;
  mean_wall_s giu nguyen ca thoi gian timeout vuot han.
- paired_runtime.csv: chi so sanh hai phuong phap khi ca hai deu toi uu
  trong ca hai dot, tren dung cung instance va ma hoa.
- paired_encoding.csv: so sanh thoi gian hai ma hoa tren tap chung toi uu.
- paired_sizes.csv: chi dung instance co thong ke ca hai ma hoa va hai dot.
- overruns.csv: nam timeout co wall time lon hon 72 giay.
- analysis.json: nguon, SHA-256, kiem tra bao phu, tong hop va cac bang ghep cap.
- experiments.tex: phan van ban bien tap; script khong ghi de tep nay.
- cac tep *.tex khac: hang bang duoc tao tu CSV, dung trong bao cao.
- cac tep *.pdf: bieu do vector, tao bang cnsplots ket hop Matplotlib.

OPTIMAL phai dong thoi co optimality_proven=True. SAT trong cot status
cua cac CSV nay la nhan hien thi cho OPTIMAL, khong phai incumbent chua toi uu.
Timeout co incumbent khong duoc tinh la toi uu.
PAR-2 = thoi gian that neu toi uu, 72 giay neu timeout; do khong phai
thoi gian that cua mot timeout. mean_wall_s khong cat ve 36 giay.
Hai tep cua cung tap deu ghi repeat=1; cohort duoc nhan dien bang tep nguon.
Gia tri o trong ngoac cua cac bang chi tiet la so lan toi uu trong hai dot.

CSV khong chua day du lich hay commit luc chay. Kiem tra tong hop xac nhan
co du 2760 dong, khong trung khoa trong tung tep, gia tri toi uu nhat quan,
can dinh va bat bien dien nang dung voi dau vao cuc bo; khong tu tao ra
chung nhan doc lap cho lich hoac cho UNSAT.
