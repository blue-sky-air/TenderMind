"""Standardized parsing output contract (Page/Block/Warning/Metadata)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.schemas.enums import DocumentRole, MaterialType
from app.schemas.evidence import BBox


class WarningItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str = Field(min_length=1)
    message: str = Field(min_length=1)
    severity: Literal["info", "warning", "error"] = "warning"
    page_number: int | None = Field(default=None, ge=1)
    block_ids: list[str] = Field(default_factory=list)

    @field_validator("code", "message")
    @classmethod
    def _check_non_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("value must not be blank")
        return value


class ParsedLine(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str = Field(min_length=1)
    bbox: BBox | None = None


class ParsedTable(BaseModel):
    model_config = ConfigDict(extra="forbid")

    rows: list[list[str]] = Field(default_factory=list)
    bbox: BBox | None = None
    warnings: list[WarningItem] = Field(default_factory=list)


class ParsedBlock(BaseModel):
    model_config = ConfigDict(extra="forbid")

    block_id: str = Field(min_length=1)
    page_number: int = Field(ge=1)
    block_type: Literal["text", "heading", "list", "table", "other"] = "text"
    text: str = Field(min_length=1)
    bbox: BBox | None = None
    lines: list[ParsedLine] = Field(default_factory=list)
    table: ParsedTable | None = None
    warnings: list[WarningItem] = Field(default_factory=list)

    @field_validator("block_id")
    @classmethod
    def _check_block_id(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("block_id must not be blank")
        return value

    @field_validator("text")
    @classmethod
    def _check_text(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("block text must not be blank")
        return value


class ParsedPage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    page_number: int = Field(ge=1)
    printed_page_number: int | None = Field(default=None, ge=1)
    text: str = ""
    needs_ocr: bool = False
    blocks: list[ParsedBlock] = Field(default_factory=list)
    warnings: list[WarningItem] = Field(default_factory=list)

    @model_validator(mode="after")
    def _check_page_blocks(self) -> ParsedPage:
        seen: set[str] = set()
        for block in self.blocks:
            if block.page_number != self.page_number:
                raise ValueError(
                    f"block {block.block_id} page_number {block.page_number} does not match "
                    f"page {self.page_number}"
                )
            if block.block_id in seen:
                raise ValueError(f"duplicate block_id {block.block_id} on page {self.page_number}")
            seen.add(block.block_id)
        return self


class ParseMetadata(BaseModel):
    model_config = ConfigDict(extra="forbid")

    provider: str = Field(min_length=1)
    version: str = Field(min_length=1)
    mode: Literal["local", "remote"]
    external_processing_used: bool = False
    duration_ms: int | None = Field(default=None, ge=0)
    raw_output_path: str | None = None


class ParsedDocument(BaseModel):
    model_config = ConfigDict(extra="forbid")

    document_id: str = Field(min_length=1)
    file_name: str = Field(min_length=1)
    document_role: DocumentRole
    material_type: MaterialType | None = None
    page_count: int = Field(ge=1)
    pages: list[ParsedPage] = Field(min_length=1)
    parser: ParseMetadata
    warnings: list[WarningItem] = Field(default_factory=list)

    @model_validator(mode="after")
    def _check_document(self) -> ParsedDocument:
        if self.document_role == DocumentRole.enterprise_material and self.material_type is None:
            raise ValueError("enterprise_material documents require material_type")
        if self.document_role == DocumentRole.tender and self.material_type is not None:
            raise ValueError("tender documents must not set material_type")
        if len(self.pages) != self.page_count:
            raise ValueError(
                f"page_count {self.page_count} does not match number of pages {len(self.pages)}"
            )
        page_numbers = [page.page_number for page in self.pages]
        expected = list(range(1, self.page_count + 1))
        if page_numbers != expected:
            raise ValueError(
                f"page numbers must be contiguous from 1 to {self.page_count}, got {page_numbers}"
            )
        block_ids: set[str] = set()
        for page in self.pages:
            for block in page.blocks:
                if block.block_id in block_ids:
                    raise ValueError(f"duplicate block_id {block.block_id} across document")
                block_ids.add(block.block_id)
        return self
