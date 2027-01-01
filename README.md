# Repository Coverage

[Full report](https://htmlpreview.github.io/?https://github.com/oemof/oemof-solph/blob/python-coverage-comment-action-data/htmlcov/index.html)

| Name                                                        |    Stmts |     Miss |   Branch |   BrPart |      Cover |   Missing |
|------------------------------------------------------------ | -------: | -------: | -------: | -------: | ---------: | --------: |
| src/oemof/solph/\_\_init\_\_.py                             |       19 |        0 |        0 |        0 |    100.00% |           |
| src/oemof/solph/\_console\_scripts.py                       |       34 |        0 |        6 |        0 |    100.00% |           |
| src/oemof/solph/\_energy\_system.py                         |      148 |        7 |       70 |        7 |     92.66% |93-\>95, 191-192, 266-\>269, 272-\>275, 337, 387-391, 397-401 |
| src/oemof/solph/\_groupings.py                              |       32 |        0 |       12 |        3 |     93.18% |76-\>79, 90-\>93, 102-\>105 |
| src/oemof/solph/\_helpers.py                                |       27 |        2 |       10 |        0 |     94.59% |   119-121 |
| src/oemof/solph/\_models.py                                 |      223 |        0 |       90 |        0 |    100.00% |           |
| src/oemof/solph/\_options.py                                |      167 |        2 |       30 |        1 |     97.46% |   170-171 |
| src/oemof/solph/\_plumbing.py                               |      103 |        0 |       26 |        0 |    100.00% |           |
| src/oemof/solph/\_results.py                                |      145 |        5 |       60 |        4 |     95.61% |110, 112, 264, 276-\>274, 299-300 |
| src/oemof/solph/buses/\_\_init\_\_.py                       |        2 |        0 |        0 |        0 |    100.00% |           |
| src/oemof/solph/buses/\_bus.py                              |       40 |        0 |       16 |        2 |     96.43% |57-\>59, 59-\>61 |
| src/oemof/solph/components/\_\_init\_\_.py                  |       13 |        0 |        0 |        0 |    100.00% |           |
| src/oemof/solph/components/\_converter.py                   |       57 |        2 |       24 |        1 |     96.30% |110-\>113, 249-250 |
| src/oemof/solph/components/\_extraction\_turbine\_chp.py    |       12 |        0 |        0 |        0 |    100.00% |           |
| src/oemof/solph/components/\_generic\_chp.py                |      153 |       15 |       20 |        8 |     86.71% |135-\>137, 179, 217-221, 352, 494, 508-516, 530-536, 551 |
| src/oemof/solph/components/\_generic\_storage.py            |      524 |       14 |      174 |       11 |     94.99% |198-\>200, 633, 706-709, 855-\>862, 857-\>855, 1001-1002, 1583, 1668-\>1675, 1670-\>1668, 1712-1718, 1945-1952 |
| src/oemof/solph/components/\_link.py                        |       62 |        2 |       24 |        5 |     91.86% |98-\>100, 179, 192-\>exit, 193-\>192, 194-\>193, 207 |
| src/oemof/solph/components/\_offset\_converter.py           |      129 |       28 |       34 |        3 |     80.98% |196, 214, 264-306, 365 |
| src/oemof/solph/components/\_sink.py                        |       12 |        0 |        4 |        0 |    100.00% |           |
| src/oemof/solph/components/\_source.py                      |       12 |        0 |        4 |        0 |    100.00% |           |
| src/oemof/solph/components/\_variable\_split\_converter.py  |      108 |        0 |       38 |        0 |    100.00% |           |
| src/oemof/solph/constraints/\_\_init\_\_.py                 |       12 |        0 |        0 |        0 |    100.00% |           |
| src/oemof/solph/constraints/equate\_flows.py                |       24 |        0 |       10 |        1 |     97.06% |   67-\>63 |
| src/oemof/solph/constraints/equate\_variables.py            |        9 |        0 |        2 |        1 |     90.91% | 106-\>109 |
| src/oemof/solph/constraints/flow\_count\_limit.py           |       34 |        0 |       14 |        1 |     97.92% | 115-\>107 |
| src/oemof/solph/constraints/integral\_limit.py              |       34 |        6 |       20 |        5 |     79.63% |150-156, 159, 177-\>183, 184, 226 |
| src/oemof/solph/constraints/investment\_limit.py            |       28 |       15 |       14 |        0 |     40.48% |     42-64 |
| src/oemof/solph/constraints/shared\_limit.py                |       18 |        0 |        4 |        0 |    100.00% |           |
| src/oemof/solph/constraints/storage\_level.py               |       79 |       38 |       20 |        2 |     51.52% |124-189, 202, 273-339, 352 |
| src/oemof/solph/flows/\_\_init\_\_.py                       |        2 |        0 |        0 |        0 |    100.00% |           |
| src/oemof/solph/flows/\_flow.py                             |      133 |        0 |       52 |        1 |     99.46% | 254-\>260 |
| src/oemof/solph/flows/\_invest\_non\_convex\_flow\_block.py |      104 |        1 |       24 |        2 |     97.66% |140-\>exit, 308 |
| src/oemof/solph/flows/\_investment\_flow\_block.py          |      114 |        9 |       46 |        3 |     90.00% |209-\>exit, 449-456, 467-475, 486-492, 593 |
| src/oemof/solph/flows/\_non\_convex\_flow\_block.py         |       54 |        1 |       10 |        2 |     95.31% |93-\>92, 141 |
| src/oemof/solph/flows/\_shared.py                           |      175 |        4 |       46 |        6 |     95.48% |366, 376, 464, 492, 623-\>622, 651-\>650 |
| src/oemof/solph/flows/\_simple\_flow\_block.py              |       92 |        0 |       40 |        1 |     99.24% | 389-\>388 |
| src/oemof/solph/helpers.py                                  |       21 |        1 |        8 |        2 |     89.66% |29, 38-\>40 |
| src/oemof/solph/processing.py                               |      369 |       65 |      156 |       14 |     82.29% |67, 70-\>exit, 82, 113-\>110, 116-118, 169-175, 209-216, 282, 287, 314-324, 339, 346, 436-472, 514, 561, 687-701, 740-743, 845, 848-851, 863-864, 987 |
| src/oemof/solph/views.py                                    |      133 |        3 |       50 |        5 |     95.63% |74, 97, 102, 312-\>315, 358-\>360 |
| **TOTAL**                                                   | **3457** |  **220** | **1158** |   **91** | **92.18%** |           |


## Setup coverage badge

Below are examples of the badges you can use in your main branch `README` file.

### Direct image

[![Coverage badge](https://raw.githubusercontent.com/oemof/oemof-solph/python-coverage-comment-action-data/badge.svg)](https://htmlpreview.github.io/?https://github.com/oemof/oemof-solph/blob/python-coverage-comment-action-data/htmlcov/index.html)

This is the one to use if your repository is private or if you don't want to customize anything.

### [Shields.io](https://shields.io) Json Endpoint

[![Coverage badge](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/oemof/oemof-solph/python-coverage-comment-action-data/endpoint.json)](https://htmlpreview.github.io/?https://github.com/oemof/oemof-solph/blob/python-coverage-comment-action-data/htmlcov/index.html)

Using this one will allow you to [customize](https://shields.io/endpoint) the look of your badge.
It won't work with private repositories. It won't be refreshed more than once per five minutes.

### [Shields.io](https://shields.io) Dynamic Badge

[![Coverage badge](https://img.shields.io/badge/dynamic/json?color=brightgreen&label=coverage&query=%24.message&url=https%3A%2F%2Fraw.githubusercontent.com%2Foemof%2Foemof-solph%2Fpython-coverage-comment-action-data%2Fendpoint.json)](https://htmlpreview.github.io/?https://github.com/oemof/oemof-solph/blob/python-coverage-comment-action-data/htmlcov/index.html)

This one will always be the same color. It won't work for private repos. I'm not even sure why we included it.

## What is that?

This branch is part of the
[python-coverage-comment-action](https://github.com/marketplace/actions/python-coverage-comment)
GitHub Action. All the files in this branch are automatically generated and may be
overwritten at any moment.