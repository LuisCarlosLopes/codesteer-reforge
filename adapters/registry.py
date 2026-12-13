"""Registro plugável de Source Adapters agnóstico de linguagem."""

from __future__ import annotations

from pathlib import Path

from adapters.base import DetectionResult, SourceAdapter
from adapters.default_atlas import DefaultAtlasAdapter
from adapters.delphi import DelphiAdapter
from adapters.vb6 import VB6Adapter


class AdapterRegistry:
    """Mantém e seleciona adaptadores compatíveis de acordo com a maior confiança."""

    def __init__(self) -> None:
        self._adapters: dict[str, SourceAdapter] = {}

    def register(self, adapter: SourceAdapter) -> None:
        """Registra um adaptador pelo seu nome único."""
        if not getattr(adapter, "name", "").strip():
            raise ValueError("O SourceAdapter precisa definir um atributo 'name' não vazio.")
        self._adapters[adapter.name] = adapter

    def list_adapters(self) -> list[str]:
        """Retorna os nomes dos adaptadores registrados na ordem de registro."""
        return list(self._adapters.keys())

    def get(self, name: str) -> SourceAdapter:
        """Obtém um adaptador registrado pelo nome."""
        if name not in self._adapters:
            available = ", ".join(self._adapters.keys()) or "(nenhum)"
            raise KeyError(
                f"SourceAdapter '{name}' não registrado. Disponíveis: {available}"
            )
        return self._adapters[name]

    def detect_best(self, repo_path: Path) -> tuple[SourceAdapter, DetectionResult]:
        """Executa detecção em todos os adaptadores e retorna o melhor candidato compatível."""
        if not self._adapters:
            raise RuntimeError("Nenhum SourceAdapter registrado no AdapterRegistry.")

        candidates: list[tuple[float, int, SourceAdapter, DetectionResult]] = []
        for idx, adapter in enumerate(self._adapters.values()):
            result = adapter.detect(repo_path)
            if result.matched:
                # Em caso de empate de confiança, preserva determinismo pela ordem de registro,
                # dando prioridade a adaptadores especializados frente ao fallback padrão.
                is_specialized = 1 if adapter.name != "default_atlas" else 0
                candidates.append((result.confidence, is_specialized, adapter, result))
                _ = idx

        if not candidates:
            raise RuntimeError(
                f"Nenhum SourceAdapter compatível encontrado para o repositório: {repo_path}"
            )

        # Seleciona a maior confiança; em empate, adaptador especializado vence o fallback.
        best_confidence, best_specialized, best_adapter, best_result = max(
            candidates,
            key=lambda item: (item[0], item[1]),
        )
        _ = (best_confidence, best_specialized)
        return best_adapter, best_result


def create_default_registry() -> AdapterRegistry:
    """Cria o registro padrão com DefaultAtlasAdapter e os adaptadores retrocompatíveis (VB6/Delphi)."""
    registry = AdapterRegistry()
    registry.register(DefaultAtlasAdapter())
    registry.register(VB6Adapter())
    registry.register(DelphiAdapter())
    return registry
