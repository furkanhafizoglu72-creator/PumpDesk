"""Deterministic synthetic cases only. No real mints or social data."""

import json

from veto import verdict

NOW = 10000
MOCK = {
    "mint": "EXAMPLE",
    "as_of": NOW,
    "source": "MOCK",
    "scans": [9880, 9940, 10000],
    "age_minutes": 30,
    "mint_revoked": True,
    "freeze_revoked": True,
    "linked_wallets": False,
    "dev_history_clean": True,
    "lp_locked_pct": 98,
    "top10_pct": 20,
    "dev_pct": 1,
    "smart_money_verified": True,
    "wallet_ref": "MOCK_WALLET",
    "early_pct": 4,
    "organic": True,
    "phase": "early",
    "bot_cluster": False,
    "event_48h": False,
    "post_ref": "MOCK_POST",
    "quote": "MOCK",
    "threat_24h": "LP withdrawal",
    "visible": False,
    "shared_funder": False,
    "pool": 60000,
    "fdv": 500000,
    "lp_change_1h_pct": 2,
    "tx_1h": 300,
    "volume_1h": 50000,
    "inflated_volume": False,
    "targets": [0.2, 0.4, 0.6],
    "stop_fraction": 0.1,
    "watch_seconds": 15,
    "watch_ready": True,
    "order_min": 5,
    "positions": 0,
    "blocked": False,
    "already_held": False,
    "cash": 80,
    "equity": 80,
    "day_loss": 0,
    "risk_clear": True,
}
CASES = [
    ("Veri yok", "Saatlik fiyat verisi bu sekiz inceleme için yetmiyor.", {}),
    (
        "Geliştirici %31",
        "Geliştiricinin payı %3 sınırının üzerinde.",
        dict(MOCK, dev_pct=31, top10_pct=45),
    ),
    ("Ortak fonlayıcı", "İlk cüzdanlar aynı kaynaktan fonlandı.", dict(MOCK, shared_funder=True)),
    ("Sahte ilgi", "Organik olmayan sosyal medya hareketi var.", dict(MOCK, bot_cluster=True)),
    (
        "Risk belirsiz",
        "24 saat içinde zarar yaratabilecek olay tanımlanmadı.",
        dict(MOCK, threat_24h=""),
    ),
    ("Havuz sıçradı", "Likidite bir saatte %20 arttı.", dict(MOCK, lp_change_1h_pct=20)),
    ("Çıkış izlenmiyor", "15 saniyelik çıkış kontrolü hazır değil.", dict(MOCK, watch_ready=False)),
    ("Üç açık pozisyon", "Dördüncü pozisyona izin yok.", dict(MOCK, positions=3)),
    ("Tüm koşullar", "Örnek veride tüm kontroller geçti. Yalnızca incelemeye alınır.", MOCK),
]

if __name__ == "__main__":
    print(json.dumps([dict(name=n, description=s, **verdict(d, NOW)) for n, s, d in CASES]))
