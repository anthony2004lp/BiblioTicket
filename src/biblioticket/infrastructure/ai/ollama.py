"""Adaptador HTTP local para Ollama. Sin dependencias externas."""

import json
import urllib.error
import urllib.parse
import urllib.request

LOOPBACK = {"127.0.0.1", "localhost", "::1"}


class AIUnavailable(RuntimeError):
    """El servicio local no está disponible o rechazó la petición."""


def validate_endpoint(value):
    value = (value or "").strip().rstrip("/")
    parsed = urllib.parse.urlparse(value)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise ValueError("Escriba un endpoint HTTP local válido.")
    if parsed.hostname not in LOOPBACK:
        raise ValueError(
            "Por seguridad, la IA solo se conecta a 127.0.0.1 o localhost."
        )
    return value


class LocalRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise AIUnavailable("Ollama devolvió una redirección inesperada.")


class Ollama:
    def __init__(self, endpoint, model, embed_model="", timeout=120):
        self.endpoint = validate_endpoint(endpoint)
        self.model = (model or "").strip()
        self.embed_model = (embed_model or "").strip()
        self.timeout = max(5, min(int(timeout or 120), 600))

    def request(self, path, payload=None):
        data = json.dumps(payload).encode() if payload is not None else None
        request = urllib.request.Request(
            self.endpoint + path,
            data=data,
            headers={"Content-Type": "application/json"},
            method="POST" if data else "GET",
        )
        try:
            opener = urllib.request.build_opener(
                urllib.request.ProxyHandler({}), LocalRedirects()
            )
            with opener.open(request, timeout=self.timeout) as response:
                return json.loads(response.read().decode())
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode(errors="replace")[:300]
            if payload and exc.code == 404 and "model" in detail.lower():
                raise AIUnavailable(
                    f"Ollama no encuentra el modelo {payload.get('model')}."
                ) from exc
            raise AIUnavailable(
                f"Ollama respondió con error {exc.code}. {detail}"
            ) from exc
        except (urllib.error.URLError, OSError) as exc:
            if isinstance(getattr(exc, "reason", exc), TimeoutError):
                raise AIUnavailable(
                    f"Ollama superó el tiempo de espera de {self.timeout} segundos."
                ) from exc
            raise AIUnavailable(
                "No se pudo conectar con Ollama en "
                f"{self.endpoint}. Compruebe que el servicio esté iniciado."
            ) from exc
        except json.JSONDecodeError as exc:
            raise AIUnavailable("Ollama devolvió una respuesta no válida.") from exc

    def models(self):
        data = self.request("/api/tags")
        return [item.get("name", "") for item in data.get("models", [])]

    def available(self):
        try:
            self.models()
            return True
        except AIUnavailable:
            return False

    def generate(
        self, prompt, system="", temperature=0.2, context=4096, *, schema=None
    ):
        if not self.model:
            raise AIUnavailable("Configure un modelo de IA en Configuración.")
        payload = {
            "model": self.model,
            "prompt": prompt + "\n/no_think"
            if self.model.split(":")[0] == "qwen3"
            else prompt,
            "system": system,
            "stream": False,
            "think": False,
            "keep_alive": "2m",
            "options": {
                "temperature": temperature,
                "num_ctx": int(context),
            },
        }
        if schema:
            payload["format"] = schema
        data = self.request("/api/generate", payload)
        answer = (data.get("response") or "").strip()
        if "</think>" in answer:
            answer = answer.partition("</think>")[2].strip()
        elif answer.startswith("<think>"):
            answer = ""
        if not answer:
            raise AIUnavailable("El modelo devolvió una respuesta vacía.")
        return answer

    def grounded(self, prompt, system, codes, context):
        schema = {
            "type": "object",
            "properties": {
                "respuesta": {"type": "string"},
                "fuentes": {
                    "type": "array",
                    "items": {"type": "string", "enum": codes},
                },
            },
            "required": ["respuesta", "fuentes"],
        }
        raw = self.generate(
            prompt,
            system + " Devuelve JSON. En fuentes enumera los códigos "
            "que sustentan la respuesta. Si falta evidencia devuelve una lista vacía.",
            context=context,
            schema=schema,
        )
        try:
            result = json.loads(raw)
            answer, sources = result["respuesta"], result["fuentes"]
            if (
                not isinstance(answer, str)
                or not isinstance(sources, list)
                or not set(sources) <= set(codes)
            ):
                raise ValueError()
        except (KeyError, TypeError, ValueError) as exc:
            raise AIUnavailable(
                "Qwen devolvió una respuesta con formato de fuentes inválido."
            ) from exc
        if not sources:
            return ""
        return (
            answer + "\n\n" + " ".join(f"[{code}]" for code in dict.fromkeys(sources))
        )

    def embed(self, value):
        if not self.embed_model:
            raise AIUnavailable("No hay modelo de embeddings configurado.")
        data = self.request(
            "/api/embeddings", {"model": self.embed_model, "prompt": value}
        )
        vector = data.get("embedding")
        if not isinstance(vector, list) or not vector:
            raise AIUnavailable("El modelo no devolvió un vector válido.")
        return [float(item) for item in vector]
