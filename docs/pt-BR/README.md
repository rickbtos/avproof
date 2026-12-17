# avproof (documentação em português)

**Um portão de verificação para áudio e vídeo renderizados: confere o
próprio arquivo, guarda um recibo que prova qual arquivo passou e impede a
entrega de um que não passou.**

> Situação: 0.1.3, alfa, candidata à publicação, ainda não publicada. A documentação principal está
> em inglês ([README](../../README.md)); esta página a complementa.

## O problema

Ferramentas de vídeo feitas por e para agentes de IA podem terminar com
código 0 e ainda assim gerar um arquivo errado: quadro congelado, quadro
preto, áudio ausente ou mudo, tamanho errado. Já existem bons detectores. O
que falta é uma resposta neutra para três perguntas diferentes:

| Pergunta | Propriedade | O que o avproof faz |
|---|---|---|
| Este é exatamente o arquivo e a spec que foram checados? | **Integridade** | Grava o SHA-256 da mídia e da spec no recibo; `verify` recusa outro arquivo, outra spec ou recibo editado (saída 4) |
| O arquivo cumpre a spec? | **Conformidade** | Checagens próprias com FFmpeg e resultados de verificadores externos com proveniência comprovada; resultado desconhecido ou incompleto é erro, nunca aprovação |
| O resultado é confiável? | **Autenticidade** | Um recibo sem assinatura não a comprova. `verify --recheck` mede de novo; uma assinatura externa (por exemplo cosign) identifica quem garante |

## Uso rápido

Requisitos: Python 3.10+, FFmpeg e ffprobe no `PATH`. Uma dependência:
PyYAML (MIT).

```bash
avproof check video.mp4 --spec examples/specs/web-1080p-landscape.yaml
avproof gate video.mp4 --spec examples/specs/web-1080p-landscape.yaml --receipt video.mp4.avproof.json
python examples/demo/run_demo.py      # demonstração completa com vídeos sintéticos
```

Códigos de saída: `0` aprovado, `1` reprovado, `2` erro, `3` com exceções
não aceitas pela política, `4` recibo inválido para este arquivo e spec.

Entregas só de áudio (master WAV, podcast) são medidas pelo fluxo de áudio;
a spec delas apenas não declara vídeo. Medição ausente, valor não finito ou
loudness no piso de medição (-70 LUFS) é erro (saída 2), que nenhuma
exceção cobre, e nunca aprovação.

## Intenção declarada e exceções

- **Intenção declarada (`allow` na spec):** trechos onde preto, silêncio ou
  imagem parada são propositais, cada um com justificativa. Um trecho
  detectado inteiramente dentro passa e aparece como declarado; um que
  ultrapassa a borda reprova. Evita falsos positivos em obras
  cinematográficas.
- **Exceções autorizadas (arquivo de waivers):** aceitação de uma falha
  específica, com justificativa e aprovador. A falha continua registrada
  como falha e o veredito vira `waived` (saída 3), nunca `pass`. O `gate` só
  aceita com `--accept-waivers-from` apontando para o arquivo do
  responsável, e só se cada exceção do recibo for idêntica a ele.

## Verificadores externos

O avproof executa ou importa o qc-skill e o rendercheck (ambos MIT,
instalados à parte). Uma aprovação externa só vale quando o avproof
consegue provar que ela é deste arquivo e desta configuração, executando a
ferramenta ele mesmo. Relatórios importados podem reprovar, mas suas
aprovações viram erro. Avisos que um verificador emite junto com a
aprovação aparecem em `warnings` na saída `--json` e no modo texto.

## Limitações da 0.1

- Um recibo sem assinatura pode ser forjado de forma consistente por quem
  consegue recalculá-lo. O `verify` confere severidade, proveniência e
  forma das mensagens externas contra a spec, mas uma reprovação reescrita
  como aprovação bem formada só é detectada por `--recheck` ou assinatura.
- `--recheck` mede de novo as checagens próprias e reexecuta os
  verificadores externos que o próprio avproof executou; relatórios
  importados não podem ser reexecutados. Um verificador ausente na máquina
  vira aviso, exceto quando ele é exigido por `--require-checker`: desde a
  0.1.3, o `--recheck` então falha com `RECHECK_REQUIRED_UNAVAILABLE`
  (código 2).
- Um arquivo de mídia por recibo; manifesto de pastas fica para depois.
- Testado no Windows com Python 3.12 (0.1.3) e no Linux com Python 3.13 até
  a 0.1.1. macOS, Python 3.10/3.11, o CI e a GitHub Action ainda não foram
  executados (veja `docs/testing/test-report.md`).

Licença Apache 2.0.
