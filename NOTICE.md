# Trabajo de terceros

El repositorio no incluye estos programas. `instalar.ps1` los baja de su sitio oficial, cada uno con su licencia:

- [OpenRGB](https://codeberg.org/OpenRGB/OpenRGB) 1.1, GPL-2.0. Se usa como programa aparte. Solo se cambia el nombre del ejecutable, a `PrismaLuces.exe`.
- [LibreHardwareMonitor](https://github.com/LibreHardwareMonitor/LibreHardwareMonitor) 0.9.6, MPL-2.0.
- [PawnIO](https://github.com/namazso/PawnIO.Setup) 2.2.0, el controlador firmado que usan los dos anteriores.
- [uv](https://github.com/astral-sh/uv), MIT o Apache-2.0, y las librerías de `requirements.txt`.

El protocolo USB del hub UNI FAN TL se escribió a partir de la documentación de estos proyectos. Gracias:

- [FanControl.LianLi](https://github.com/lewisgibson/FanControl.LianLi)
- [lian-li-linux](https://github.com/sgtaziz/lian-li-linux)

Los datos de las gráficas AMD usan [ADLX](https://github.com/GPUOpen-LibrariesAndSDKs/ADLX), que instala el propio driver.
