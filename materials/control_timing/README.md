# Источники по быстродействию и дискретизации управления

Подборка от 15.11.2026 для [отчёта QS2/R0](../../docs/f06_qs2_frequency_review.md).
Это дополнение к [обзору ослабления поля](../field_weakening/README.md).
Скачанные PDF проверены чтением текста; контрольные суммы — в
[manifest.json](manifest.json). Полные книги и закрытые статьи не скачивались.

| Источник | Что использовано | Локальная копия |
|---|---|---|
| [TI SPRACL1B, Quick Response Control of PMSM Using Fast Current Loop, ред. 2020](https://www.ti.com/lit/an/spracl1b/spracl1b.pdf) | §9: исходная полоса fs/18; §11: частотные измерения, различие частоты среза и замкнутой полосы, роль малой задержки | [PDF](TI_SPRACL1B_Fast_Current_Loop.pdf) |
| [Imperix PN142, Discrete control delay identification](https://imperix.com/doc/help/discrete-control-delay) | Сумма задержек датчика, вычисления и модулятора; зависимость от фаз АЦП и обновления PWM | [PDF](Imperix_PN142_delay.pdf) |
| [Imperix TN111, Field oriented control of PMSM](https://imperix.com/doc/implementation/field-oriented-control-of-pmsm) | Настройка токового ПИ через L/R и суммарную задержку | Веб-страница прочитана |
| [Hinkkanen et al., Current Control for Synchronous Motor Drives: Direct Discrete-Time Pole-Placement Design, IEEE TIA 52(2), 2016](https://doi.org/10.1109/TIA.2015.2495288) | Малое отношение частоты выборки к электрической частоте, удержание напряжения в неподвижных координатах, дискретное проектирование | [Авторская рукопись из Aalto](Hinkkanen_2016_discrete_current_control.pdf) |
| [NXP AN13038, MCSPTR2A5775E, 2020](https://www.nxp.com/docs/en/application-note/AN13038.pdf) | 100 мкс ток / 1 мс скорость; синхронизация измерения тока и положения; пример автомобильного FOC с FW | [PDF](NXP_AN13038.pdf) |
| [MathWorks: Tune Field-Oriented Controllers for a PMSM](https://www.mathworks.com/help/slcontrol/ug/tune-field-oriented-controllers-for-a-pmsm-using-closed-loop-pid-autotuner-block.html) | Раздельные цели внутренних/внешних контуров; пример 2200/2500 и 300 рад/с, запасы 60°/70° | Веб-страница прочитана |
| [MathWorks: Field Oriented Control Autotuner](https://www.mathworks.com/help/mcb/ref/fieldorientedcontrolautotuner.html) | Условия малосигнальной идентификации; смысл ωc·Ts ≤ 0,3 именно для метода настройки | Веб-страница прочитана |

Числа из примеров не считаются требованиями к нашему приводу. Выбор
3000 рад/с и начального механического диапазона 2–5 Гц — инженерные
решения для исследования, обоснованные в отчёте. Сам FOC Autotuner не запускался.
PDF Aalto — доступная авторская версия для исследовательского использования;
издательская пагинация может отличаться.
