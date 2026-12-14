"""Skema JSON untuk entity extraction (tahap 5) dan respons API."""
from __future__ import annotations
from typing import Literal, Optional
from pydantic import BaseModel, Field, field_validator

Diet = Literal["vegetarian", "vegan", "halal", "pescatarian"]
Pref = Literal["pedas", "tidak_pedas", "mudah", "cepat", "berkuah", "goreng", "manis"]
RefKonteks = Literal["tidak_ada", "resep_terakhir", "resep_ke_n"]


class Bahan(BaseModel):
    nama: str = Field(description="Nama bahan dalam bahasa Indonesia, huruf kecil, tanpa jumlah/satuan. Contoh: 'bawang putih'")
    jumlah: Optional[float] = Field(default=None, description="Angka jumlah jika disebut (pecahan jadi desimal: setengah=0.5). Null jika tidak disebut")
    satuan: Optional[str] = Field(default=None, description="Satuan baku: gram, kilogram, mililiter, liter, sendok_makan, sendok_teh, cup, buah, butir, siung, lembar, batang, kaleng, potong, ekor, ikat, bungkus. Null jika tidak disebut")


class EntityExtraction(BaseModel):
    bahan: list[Bahan] = Field(default_factory=list, description="Bahan yang dimiliki / diinginkan pengguna")
    bahan_dikecualikan: list[str] = Field(default_factory=list, description="Bahan yang dihindari: alergi, pantangan, 'tanpa X'")
    nama_resep: Optional[str] = Field(default=None, description="Nama masakan yang disebut, mis. 'rendang'. Null jika tidak ada")
    negara: list[str] = Field(default_factory=list, description="Negara/masakan khas yang diminta, memakai nama negara bahasa Indonesia (Indonesia, Italia, Jepang, ...)")
    diet: list[Diet] = Field(default_factory=list, description="Preferensi diet yang disebut")
    preferensi: list[Pref] = Field(default_factory=list, description="Preferensi masakan: pedas, tidak_pedas, mudah (gampang/simpel/pemula), cepat, berkuah, goreng, manis")
    referensi: RefKonteks = Field(default="tidak_ada", description="'resep_terakhir' jika merujuk resep yang baru dibahas ('resep itu', 'tadi'), 'resep_ke_n' jika menyebut urutan ('yang kedua'), selain itu 'tidak_ada'")
    nomor_resep: Optional[int] = Field(default=None, description="Urutan resep (1-based) jika referensi='resep_ke_n'")
    intent_hint: Optional[str] = Field(default=None, description="Perkiraan intent pengguna, hanya diisi bila diminta")


class TurnUnderstanding(BaseModel):
    """Pemahaman percakapan lanjutan oleh Gemini dengan kesadaran penuh terhadap konteks sesi."""
    intent: str = Field(
        default="cari_resep",
        description=(
            "Salah satu dari: sapaan, terima_kasih, pamit, bantuan, cari_resep, cari_resep_negara, "
            "cari_resep_tanpa_bahan, rekomendasi_resep, tanya_bahan, tanya_cara_masak, tanya_takaran, "
            "cari_pengganti_bahan, modifikasi_resep, tanya_kuliner, cek_kandungan_bahan, atur_pantangan, di_luar_topik"
        ),
    )
    is_new_topic: bool = Field(
        default=False,
        description="True jika pengguna jelas memulai topik/masakan baru yang tidak terkait resep atau pencarian sebelumnya",
    )
    referensi: RefKonteks = Field(
        default="tidak_ada",
        description="'resep_terakhir' jika merujuk resep yang sedang dibahas ('itu', 'tadi', 'susunya'), 'resep_ke_n' jika menyebut urutan ('yang kedua'), selain itu 'tidak_ada'",
    )
    nomor_resep: Optional[int] = Field(default=None, description="Urutan 1-based jika referensi='resep_ke_n'")
    target_recipe_name: Optional[str] = Field(default=None, description="Nama resep yang dirujuk dari daftar sebelumnya atau resep baru")
    bahan: list[Bahan] = Field(default_factory=list)
    bahan_dikecualikan: list[str] = Field(default_factory=list)
    negara: list[str] = Field(default_factory=list)
    diet: list[Diet] = Field(default_factory=list)
    preferensi: list[Pref] = Field(default_factory=list)
    modifikasi: Optional[str] = Field(default=None, description="Ringkasan modifikasi jika intent='modifikasi_resep', mis. 'lebih manis', 'untuk 2 porsi', 'versi vegetarian'")
    servings_target: Optional[int] = Field(default=None, description="Jumlah porsi target jika disebut, mis. 2")
    want_more: bool = Field(default=False, description="True jika meminta pilihan lain / variasi berbeda")
    want_similar: bool = Field(default=False, description="True jika meminta resep yang mirip dengan resep saat ini")
    want_fewer_ingredients: bool = Field(default=False, description="True jika meminta resep dengan lebih sedikit bahan")
    substitute_target: Optional[str] = Field(default=None, description="Bahan yang ingin dicari penggantinya")
    substitute_candidate: Optional[str] = Field(default=None, description="Bahan calon pengganti jika pengguna bertanya 'X diganti Y bisa?'")
    clarification_needed: bool = Field(default=False, description="True hanya jika pesan terlalu ambigu untuk ditindaklanjuti")


class RecipeCardOut(BaseModel):
    id: int
    name: str
    country: str
    region: str
    n_ingredients: int
    n_steps: int
    matched: list[str] = []
    missing_main: list[str] = []
    optional_ingredients: list[str] = []
    score: Optional[float] = None
    emoji: str = "🍽️"
    hue: int = 140
    dietary_status: Optional[str] = None
    dietary_notes: list[str] = []
    checked_ingredients: Optional[int] = None
    image_url: Optional[str] = None
    image_credit: Optional[str] = None
    image_source_url: Optional[str] = None
    image_verified: bool = False


class GeneratedIngredient(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    quantity: str = Field(default="", max_length=40)
    unit: str = Field(default="", max_length=40)
    optional: bool = False
    available: bool = False


class GeneratedRecipe(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(min_length=1, max_length=400)
    time_minutes: int = Field(ge=1, le=240)
    servings: int = Field(ge=1, le=20)
    ingredients: list[GeneratedIngredient]
    steps: list[str]
    image_url: Optional[str] = None


class GeneratedRecipeResponse(BaseModel):
    recipes: list[GeneratedRecipe]


class ChatIn(BaseModel):
    message: str = Field(min_length=1, max_length=1000)
    session_id: Optional[str] = Field(default=None, min_length=1, max_length=128)
    focus_recipe_id: Optional[int] = Field(default=None, ge=1, description="Resep yang sedang dibuka pengguna di halaman detail (untuk pertanyaan lanjutan)")
    clear_focus: bool = Field(default=False, description="True jika pengguna secara eksplisit menghapus konteks resep aktif")

    @field_validator("message")
    @classmethod
    def _strip(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("Pesan tidak boleh kosong")
        return v


class RegenerateIn(BaseModel):
    session_id: str = Field(min_length=1, max_length=128)


class ChatOut(BaseModel):
    session_id: str
    owner_token: str
    intent: str
    reply: str
    picks: list[RecipeCardOut] = []
    entities: dict = {}
    used_gemini: bool = False
    answer_by: str = "templat"
    fallback_reason: Optional[str] = None
    quick_replies: list[str] = []
    focus_recipe: Optional[RecipeCardOut] = None
    active_restrictions: dict = {}
    generated_recipes: list[GeneratedRecipe] = []
