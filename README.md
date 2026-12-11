# TDAA: bucle de reparación guiado por pruebas

Framework en Python para reparar programas de forma automática usando la ejecución de pruebas como única fuente de verdad. Es el código que acompaña al artículo *Señales de ejecución en un bucle de reparación guiado por pruebas: una ablación en QuixBugs* (versión anterior: *Test-Driven Autonomous Agents: An Execution-Guided Framework for Automated Bug Fixing*).

Es reparación de generar y validar: un generador determinista de mutaciones propone parches y la suite los valida. El objetivo del trabajo es medir por ablación qué aporta cada señal de ejecución, no evaluar un LLM.

El bucle repite cuatro pasos hasta que la suite pasa o se agota el presupuesto:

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
# Desde Python, MutationProposer(tiebreak="random", seed=s) resuelve los empates de sospecha al azar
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
| `tdaa/oracle.py` | Oráculo diferencial: compara un parche con una referencia en entradas aleatorias y devuelve un contraejemplo y la posición de la primera diferencia |
| `tdaa/llm.py`, `tdaa/worker.py`, `tdaa/feedback.py`, `tdaa/pytest_plugin.py` | Módulos de una versión anterior; el artículo no los usa |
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
python experiments/run_scale_shared.py --quixbugs QuixBugs --out results --jobs 2  # escala con código compartido
python experiments/oracle_recall.py --quixbugs QuixBugs      # recall del oráculo con entradas de semilla 2
python experiments/analyze_review.py                         # Tarantula/DStar, significancia de P3, caso sieve
python experiments/time_repairs.py --quixbugs QuixBugs       # tiempo de pared por reparación, sin caché
python experiments/shared_ranks.py QuixBugs                  # rango de la línea defectuosa con código compartido
python experiments/analyze_tiebreak.py                       # localización y ablación con desempate aleatorio; C0 por semilla
python experiments/formulas_random_tiebreak.py               # Tarantula, Ochiai y DStar con desempate aleatorio
python experiments/property_oracle.py --quixbugs QuixBugs    # oráculo por propiedades (sin referencia) y cobertura de los generadores
```

`results/cache/` guarda el resultado de cada parche ya ejecutado, así que repetir el benchmark con esa carpeta tarda segundos. Para medir tiempos desde cero hay que borrarla. Medida desde cero (`experiments/time_first_pass.py`), la primera pasada de C1 a C3 ejecuta 3178 parches distintos en 1760 s de cómputo (unos 19 minutos de reloj con 2 procesos); el experimento de escala tarda cerca de una hora.

## Resultados principales

QuixBugs, 40 programas Python, 278 pruebas, generador determinista. Validaciones sobre los 14 programas reparados.

| Configuración | Reparados | Mediana (desempate por orden del archivo) | Mediana (desempate aleatorio, 20 semillas) | Media |
|---|---|---|---|---|
| C0 ciego (20 semillas) | 14 | 42,3 | 42,3 | 49,3 |
| C1 + traza de error | 14 | 37 | 33,2 | 43,4 |
| C2 + cobertura (Ochiai) | 14 | 21 | 27,7 | 38,9 |
| C3 + clase de falla | 14 | 21 | 27,7 | 38,6 |
| C4 + iteración | 14 | 21 | 27,7 | 38,6 |

- De los 14 parches, 8 son idénticos a la corrección de referencia, 5 son equivalentes en 400 entradas aleatorias y 1 (`depth_first_search`) sobreajusta la suite.
- C0 frente a C3: Wilcoxon p = 0,09 con desempate por orden del archivo y p = 0,29 con desempate aleatorio. La mediana de C0 por semilla va de 14 a 43,5.
- Localización (36 programas): con desempate aleatorio, Ochiai deja la línea defectuosa primera en 12,3 programas en promedio (azar: 5,3) y en un rango esperado de 3,0 frente a 4,4 del azar (Wilcoxon, p < 0,001). Con el orden del archivo acierta 8: ese desempate perjudicaba a la cobertura.
- Escala con código compartido que también ejecutan las pruebas fallidas (13 funciones, 200 validaciones): C3 repara 9 de 14 y C0 0,7. Con funciones que las pruebas fallidas no ejecutan (5 y 20 funciones), C3 repara 14 de 14 por construcción; es solo una cota favorable.
- Tiempo de pared sin caché: 0,52 s por validación; mediana por reparación de 9,6 s (C3) y 8,7 s (C0).

### Oráculos y tamaño de la suite

- Se enumeraron los 1550 parches de una edición de los 14 programas reparables, con el resultado de cada prueba y la comparación con la referencia en 400 entradas aleatorias (`experiments/generators.py`).
- Con la suite completa, 20 parches pasan todas las pruebas y 19 son correctos. La suite no rechaza ningún parche correcto.
- Si el bucle ve una sola prueba fallida, el 17,2 % de los parches que acepta son incorrectos (9,6 % con el 25 % de la suite, 7,1 % con la suite completa), y la línea defectuosa queda primera en el 5 % de los casos frente al 15,4 % con la suite completa.
- Entre los 64 parches que pasan alguna prueba fallida (45 incorrectos), el oráculo diferencial con referencia detecta los 45 y el oráculo por propiedades, sin referencia, 41; ninguno rechaza un parche correcto. Las 400 entradas ejecutan las 100 líneas de las 14 versiones de referencia.
- Con el oráculo, el bucle rechaza el parche sobreajustado de `depth_first_search` y termina sin parche; en los otros 13 programas basta una invocación del oráculo.

Uso desde Python: `Agent(executor, oracle=make_oracle(referencia, "funcion", entradas))`.

## Límites conocidos

- El sandbox aísla por proceso, no por contenedor. No conviene ejecutar código que no sea de confianza.
- El generador determinista no inserta sentencias, por eso 26 de los 40 programas quedan sin parche.
- Aceptar un parche porque pasa la suite no garantiza que sea correcto. El oráculo diferencial necesita una versión de referencia; el oráculo por propiedades no, pero no comprueba la optimalidad (falla en 4 parches de `knapsack`).
- El generador con LLM no se ha evaluado con un modelo real.
- Solo repara un archivo por tarea.
