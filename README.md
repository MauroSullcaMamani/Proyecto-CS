# TDAA: agentes autónomos guiados por pruebas

Framework en Python para reparar programas de forma automática usando la ejecución de pruebas como única fuente de verdad. Es el código que acompaña al artículo *Test-Driven Autonomous Agents: An Execution-Guided Framework for Automated Bug Fixing*.

El agente repite cuatro pasos hasta que la suite pasa o se agota el presupuesto:

1. **Observar**: corre la suite de pytest dentro de un sandbox y registra, por prueba, el resultado, la excepción y las líneas ejecutadas.
2. **Localizar**: ordena las líneas por sospecha (Ochiai, traza de error, visitas en pruebas con tiempo límite).
3. **Proponer**: pide parches a un generador. Hay dos: uno determinista (ediciones del AST) y uno que llama a un LLM.
4. **Validar**: corre la suite completa con el parche. Si pasa, lo acepta. Si no, revierte el archivo y registra el intento.

Si ningún parche de una edición funciona, conserva la edición que más pruebas arregla sin romper ninguna y vuelve al paso 1.

## Requisitos

Python 3.12 o superior (usa `sys.monitoring`), Linux o macOS (usa `fork` y `resource`).

```bash
pip install pytest pytest-timeout          # el framework
pip install matplotlib numpy pillow        # solo para regenerar figuras y capturas
```

## Uso rápido

```bash
# Repara un archivo de un proyecto hasta que sus pruebas pasen
python -m tdaa fix inventory.py --tests tests --project examples/demo_project

# Opciones: --budget 300 --depth 2 --localization {none,traceback,coverage} --write --quiet
```

El proyecto se copia a un directorio temporal; el original solo se modifica con `--write`.

Desde Python:

```python
from tdaa import Agent, AgentConfig, Sandbox, normalize_source
from tdaa.agent import Executor, RepairTask
from tdaa.proposers import MutationProposer

task = RepairTask(name="demo", workdir="/ruta/a/una/copia", target="inventory.py", tests=["tests"])
source = normalize_source(open("/ruta/a/una/copia/inventory.py").read())
with Sandbox() as sandbox:
    report = Agent(Executor(sandbox, task), MutationProposer(), AgentConfig(budget=300, depth=2)).repair(source)
print(report.fixed, report.validations, report.patch_desc)
```

### Con un modelo de lenguaje

`LLMProposer` recibe cualquier función `prompt -> texto`. `http_chat_client` sirve para APIs compatibles con `/chat/completions`:

```python
import os
from tdaa.proposers import LLMProposer, http_chat_client

client = http_chat_client("https://api.openai.com/v1", os.environ["OPENAI_API_KEY"], "nombre-del-modelo")
report = Agent(Executor(sandbox, task), LLMProposer(client, attempts=5)).repair(source)
```

El prompt incluye el archivo numerado, las pruebas que fallan con su excepción, las cinco líneas más sospechosas y los últimos intentos fallidos. Este generador está probado con un cliente simulado (`tests/test_framework.py::test_llm_proposer_with_fake_client`). No se ha evaluado con un modelo real: los resultados del artículo usan solo el generador determinista.

## Estructura

| Ruta | Contenido |
|---|---|
| `tdaa/sandbox.py`, `tdaa/_zygote.py` | Ejecución aislada: un proceso por corrida, límites de memoria, CPU y tiempo, plugin de pytest que traza líneas |
| `tdaa/localize.py` | Sospecha Ochiai y ranking de líneas |
| `tdaa/mutators.py` | Nueve operadores de edición sobre el AST |
| `tdaa/proposers.py` | Generador determinista y generador con LLM |
| `tdaa/agent.py` | Bucle del agente, presupuesto, memoria de parches, reversión, iteración |
| `tdaa/quixbugs.py` | Adaptador del benchmark QuixBugs |
| `tdaa/oracle.py` | Oráculo diferencial: compara un parche con una referencia en entradas aleatorias y devuelve un contraejemplo |
| `tdaa/cli.py` | Línea de comandos |
| `tests/` | 20 pruebas unitarias del framework |
| `examples/demo_project/` | Módulo de ejemplo con dos defectos |
| `experiments/` | Scripts del benchmark, del experimento de escala, de las figuras y de las capturas |
| `results/` | Resultados por programa, trayectorias del agente, memoria de ejecuciones y resúmenes |
| `figures/` | Figuras del artículo |

## Reproducir los experimentos

```bash
git clone https://github.com/jkoppel/QuixBugs.git           # commit usado: 4257f44
python -m pytest tests -q                                    # 20 pruebas
python experiments/run_benchmark.py --quixbugs QuixBugs --out results --jobs 2
python experiments/analyze.py                                # results/summary.json y figures/
python experiments/run_scale.py --quixbugs QuixBugs --out results --jobs 2
python experiments/analyze.py                                # añade la figura de escala
python experiments/run_enumeration.py --quixbugs QuixBugs --out results --jobs 2   # todos los parches + oráculo
python experiments/analyze_enum.py                           # sobreajuste y tamaño de la suite
python experiments/run_oracle_agent.py --quixbugs QuixBugs   # agente real con y sin oráculo
```

`results/cache/` guarda el resultado de cada parche ya ejecutado, así que repetir el benchmark con esa carpeta tarda segundos. Para medir tiempos desde cero hay que borrarla. Medida desde cero (`experiments/time_first_pass.py`), la primera pasada de C1 a C3 ejecuta 3178 parches distintos en 1760 s de cómputo (unos 19 minutos de reloj con 2 procesos); el experimento de escala tarda cerca de una hora.

## Resultados principales

QuixBugs, 40 programas Python, 278 pruebas, generador determinista.

| Configuración | Reparados | Mediana de validaciones | Media |
|---|---|---|---|
| C0 ciego (20 semillas) | 14 | 42,2 | 49,3 |
| C1 + traza de error | 14 | 37 | 43,4 |
| C2 + cobertura (Ochiai) | 14 | 21 | 38,9 |
| C3 + clase de falla | 14 | 21 | 38,6 |
| C4 + iteración | 14 | 21 | 38,6 |

- De los 14 parches, 8 son idénticos a la corrección de referencia, 4 son reescrituras equivalentes, 1 difiere pero coincide con la referencia en 5000 entradas aleatorias y 1 (`depth_first_search`) es un sobreajuste a la suite. Detalle en `results/manual_patch_review.json`.
- La cobertura coloca la línea defectuosa en primer lugar en 8 de 36 programas; al azar se esperan 5,3. La traza de error sola acierta en 1.
- La diferencia de costo entre C0 y C3 no es estadísticamente significativa con 14 programas (Wilcoxon, p = 0,09).
- Con el mismo defecto dentro de un módulo de 5 y de 20 funciones y un presupuesto de 200 validaciones, C3 repara 14 de 14 en ambos tamaños; C0 repara 7,0 y 1,3 en promedio (3 semillas). Las funciones añadidas no las ejecutan las pruebas fallidas, así que este resultado es una cota favorable para C3.

### Oráculo diferencial y tamaño de la suite

- Se enumeraron los 1550 parches de una edición de los 14 programas reparables, con el resultado de cada prueba y la comparación con la referencia en 400 entradas aleatorias (`experiments/generators.py`).
- Con la suite completa, 20 parches pasan todas las pruebas y 19 son correctos. La suite no rechaza ningún parche correcto.
- Si el agente ve una sola prueba fallida, el 17,2 % de los parches que acepta son incorrectos (9,6 % con el 25 % de la suite, 7,1 % con la suite completa). La línea defectuosa queda primera en el 5 % de los casos con una prueba y en el 15,4 % con la suite completa.
- Con el oráculo, el agente rechaza el parche sobreajustado de `depth_first_search` y termina sin parche; en los otros 13 programas basta una llamada al oráculo.

Uso desde Python: `Agent(executor, oracle=make_oracle(referencia, "funcion", entradas))`.

## Límites conocidos

- El sandbox aísla por proceso, no por contenedor. No conviene ejecutar código que no sea de confianza.
- El generador determinista no inserta sentencias, por eso 26 de los 40 programas quedan sin parche.
- Aceptar un parche porque pasa la suite no garantiza que sea correcto. El oráculo diferencial necesita una versión de referencia o una especificación ejecutable.
- Solo repara un archivo por tarea.
