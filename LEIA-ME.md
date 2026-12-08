# Copista mini

O Copista mini é um pequeno posto de digitalização para Linux: uma janela que mostra a imagem ao vivo de um scanner
de livros de câmara por cima e tira as fotografias, à mão ou sozinho. Endireita capas e folhas soltas pelo contorno,
como o [Copista para Mac](https://github.com/joseruimemory/Copista), e guarda cada livro como o Copista para Mac o
guarda; o resto do tratamento (separar as páginas de um livro aberto, planificá-las, a luz, exportar) é trabalho do
Mac. Deixa um portátil velho ficar ao pé do scanner a fotografar capas e páginas em quantidade, sem prender um Mac.
O Copista mini tem um repositório próprio, o Copista-mini; o do Copista para Mac é outro.

**Estado: versão 0.0.3, uma versão inicial.** Novo na 0.0.3: um livro aberto seguro por copos de vidro pousados nas bordas das páginas fica com o cimo e o fundo (as linhas do próprio livro acima ou abaixo dos copos passavam por uma régua, e os números das páginas e as primeiras linhas ficavam de fora), e o ecrã só fica acordado enquanto se digitaliza: com o Auto ligado, ou nos 10 minutos depois da última fotografia ou do último toque no disparador. Desde a 0.0.2, contorna e endireita capas e folhas soltas pousadas de esguelha, também à luz de um candeeiro. Foi experimentado num portátil (Omarchy, um Arch Linux com
Hyprland) com um scanner de livros. O Auto, por agora, só foi provado em sequências simuladas (os testes mais
abaixo), e ainda não numa sessão com livros a sério; o contorno e a página endireitada, em fotografias e em imagens
gravadas desse scanner, e ainda não ao vivo nele. Há arestas por limar.

*Read in English: [README.md](README.md).*

*Imagem da janela: em breve.*

## O que faz

- **Imagem ao vivo** do vidro do scanner, a partir do próprio fluxo dele, na resolução máxima.
- **O disparador**, ou a barra de espaços: a imagem seguinte é a fotografia. Um clarão no vidro e um «toc» curto
  dizem que foi tirada.
- **Auto**: depois de alguma coisa se mexer (uma página virada, uma capa pousada) e de a imagem ficar parada um
  instante (0,8 s), tira uma fotografia. Uma mão que passe sobre a mesma página não a faz tirar outra, uma mudança de
  luz sozinha não conta como movimento, e tirado o livro não fotografa nada até se pousar o seguinte; uma capa lisa
  que encha a maior parte da imagem é um livro, e é fotografada. Ligar o Auto com um livro já no sítio fotografa-o
  uma vez. O Auto espera que o livro tenha nome. Os estados, a lógica e os limiares são os da fotografia automática
  do Copista para Mac, no modo de partida, e o teste do tapete vazio também: nada no tapete se destaca com um
  contorno nítido em forma de caixa (a luz do candeeiro no tapete e os pesos de vidro redondos não o têm).
- **O contorno** do papel, desenhado no vidro tal como ele está pousado, inclinado ou direito, na linha laranja:
  por onde a página vai ser cortada. É achado de novo duas vezes por segundo, e fica onde está enquanto o novo não
  se afastar mais de 0,8 %, como no Mac, para se mexer quando o papel se mexe e não com o ruído da câmara.
- **A página**: cada fotografia de uma capa ou de uma folha solta é endireitada por esse contorno, achado outra vez
  na própria fotografia, e as tiras de tapete que ficam nas bordas são tiradas. Quando não se encontra nenhum livro
  na fotografia, a página é a fotografia inteira, e o vidro diz-o (o tapete vazio fotografado pelo Auto não dá
  página), como no Mac. Um livro aberto sai numa página só, com as duas folhas:
  não é separado pela dobra nem planificado, e a luz da página não é corrigida; para isso, o Copista para Mac faz as
  páginas outra vez a partir da fotografia («Tratar de novo»).
- **Ficheiros**: uma pasta por livro, como o Copista para Mac a guarda: `~/Copista/<livro>/originals/c0001.jpg`,
  `c0002.jpg`, … cada um o JPEG do próprio scanner na resolução máxima, gravado tal como vem (sem descodificar nem
  comprimir de novo); `pages/c0001.jpg`, … as páginas endireitadas; e `book.json`, que diz, para cada fotografia,
  onde o papel foi achado. A pasta tem o nome do livro como o Copista para Mac o escreve (minúsculas, sem acentos,
  hífenes entre as palavras: «A Horta Familiar» fica `a-horta-familiar`), nenhum número se usa duas vezes, e nenhum
  ficheiro é escrito por cima de outro. Ao lado do disparador vê-se quantas fotografias tem o livro. (As fotografias
  tiradas com a versão 0.0.1, que as guardava como `<livro>/0001.jpg`, ficam onde estão, e não entram na conta.)
- **O ecrã não se apaga enquanto se digitaliza**: com o Auto ligado ninguém toca no teclado, e a sessão não pode
  bloquear nem apagar o ecrã a meio de um livro. Fica acordada com o Auto ligado e nos 10 minutos depois da última
  fotografia, do último toque no disparador ou do Auto ligado (`awake.py`); depois, o protector de ecrã e o bloqueio
  da sessão correm como estiverem configurados, e a fotografia, o toque ou o Auto seguintes voltam a segurá-la.
- Claro e escuro, como o sistema preferir. O desenho é o do Copista para Mac.

A janela está em português de Portugal quando a língua do sistema é o português, e em inglês nos outros casos (o
`--lang` escolhe), com as palavras do Copista para Mac onde ele tem a mesma coisa a dizer. Na placa: LIVRO,
FOTOGRAFIAS e AUTO; por cima do Auto, o estado: VIRA A PÁGINA, A MEXER…, NÃO MEXAS, À ESPERA
DO LIVRO. No vidro: SEM SCANNER, A ABRIR O SCANNER, NÃO GRAVOU, FALTA O V4L2SRC DO GSTREAMER.

## Requisitos

- Linux com GTK 4.16 ou mais recente, GStreamer 1.x com o módulo Video4Linux (`v4l2src`), Python 3 com PyGObject,
  NumPy e Pillow. O `pw-play` do PipeWire toca o som do disparador; sem ele, a app fica calada.
- Um scanner de câmara por cima, ou uma câmara de documentos, que o Linux veja como câmara UVC (USB Video Class)
  normal e que envie MJPG. Foi experimentado com um scanner de livros a 5104 × 3828 em MJPG, a 10 imagens por
  segundo; para outro scanner, põe-se a resolução máxima dele em `WIDTH, HEIGHT, FPS`, no princípio de
  `copista_mini.py` (o `v4l2-ctl --list-formats-ext -d /dev/videoN` mostra o que uma câmara oferece).
- A imagem ao vivo descodifica cada fotograma a um quarto do tamanho: num portátil de dois núcleos de 2017 (um
  i5-7360U), gasta cerca de meio núcleo. O que está no tapete é visto duas vezes por segundo, para o contorno e para
  o Auto, como o Copista para Mac vê. Medido nesse portátil com o primeiro porte: cerca de 45 ms de cada vez com um
  livro pousado, o triplo com o tapete vazio, e 0,8 a 0,9 s para fazer uma página, num fio à parte, sem a imagem ao
  vivo parar. (O porte de agora demora cerca de metade num Mac, e falta medi-lo outra vez no portátil.)

Os pacotes:

| | Arch Linux (experimentado) | Debian 13 | Fedora |
|---|---|---|---|
| Python, PyGObject | `python`, `python-gobject` | `python3-gi` | `python3-gobject` |
| GTK 4 | `gtk4` | `gir1.2-gtk-4.0` | `gtk4` |
| GStreamer | `gstreamer`, `gst-plugins-base`, `gst-plugins-good` | `gir1.2-gstreamer-1.0`, `gstreamer1.0-plugins-base`, `gstreamer1.0-plugins-good` | `gstreamer1`, `gstreamer1-plugins-base`, `gstreamer1-plugins-good` |
| NumPy, Pillow | `python-numpy`, `python-pillow` | `python3-numpy`, `python3-pil` | `python3-numpy`, `python3-pillow` |
| `pw-play` (opcional) | `pipewire` | `pipewire-bin` | `pipewire-utils` |

Só a coluna do Arch Linux foi instalada e posta a correr; os nomes do Debian e do Fedora foram confirmados nas
listas de pacotes dessas distribuições.

No Arch Linux:

```sh
sudo pacman -S --needed python python-gobject gtk4 gstreamer gst-plugins-base gst-plugins-good python-numpy python-pillow
```

## Instalar e abrir

Para experimentar, na pasta deste repositório (Copista-mini):

```sh
python3 copista_mini.py
```

Para o instalar só para o utilizador, com uma entrada no menu das aplicações:

```sh
./install.sh
```

Copia a app para `~/.local/share/copista-mini` e escreve `~/.local/share/applications/copista-mini.desktop`, a
partir do modelo `copista-mini.desktop` (dentro de `$XDG_DATA_HOME` em vez de `~/.local/share`, se estiver
definido). Nada fica instalado no sistema; para actualizar, corre-se outra vez. Para o tirar, apagam-se esses dois,
e `~/.config/copista-mini`, onde fica o nome do último livro.

Opções:

```
--book NOME          o nome do livro (de partida, o último usado; também --livro)
--device /dev/videoN o dispositivo de vídeo do scanner
--lang pt|en         a língua da janela (de partida, a do sistema)
--version            a versão
```

**Qual das câmaras é o scanner.** Se o `--device` não disser qual é, o Copista mini usa a primeira câmara USB. Uma
câmara embutida que não esteja ligada por USB (a de um MacBook) nunca é escolhida, e uma câmara USB numa porta que
o sistema dá como fixa (quase sempre a câmara embutida de um portátil) só quando não houver outra. Se não encontrar
o scanner, di-lo no vidro e continua à procura, de 2 em 2 segundos, por isso o scanner pode ligar-se com a app já
aberta. Diz o mesmo quando o scanner está ligado mas não abre (o dispositivo está ocupado, ou não oferece
`WIDTH × HEIGHT` em MJPG); a razão aparece no terminal.

**Como se usa.** Escreve-se o nome do livro (o disparador fica desligado enquanto não houver nome), carrega-se em
Enter, em Esc ou no vidro, e a barra de espaços volta a ser o disparador. O nome do livro fica lembrado para a
vez seguinte. O sítio para onde vão os livros diz-se num só lugar, `BASE`, no princípio de `copista_mini.py`.
Só abre uma janela: abrir a app outra vez traz essa janela para a frente, e as opções novas não contam. Ao fechar,
a janela espera pelas páginas que ainda estejam a ser feitas.

## Os livros e o Copista para Mac

Um livro feito aqui é um livro do Copista para Mac: leva-se a pasta dele para a biblioteca do Copista para Mac (ou
aponta-se a biblioteca para ela) e lá está, com as fotografias e as páginas. No `book.json`, cada fotografia é uma
página única, com os cantos por onde foi endireitada; a palavra para o que fez a página, `"vision"`, é a que o
próprio Copista para Mac escreve numa página única endireitada, e que mostra como «endireitada». O Copista para Mac
pode fazer qualquer página outra vez a partir da fotografia intacta, à maneira dele, com a luz corrigida: «Tratar de
novo» na app, ou

```sh
copista-cli reprocess ~/Copista/o-meu-livro
```

No outro sentido também: escreve-se o nome de um livro feito no Mac e as fotografias juntam-se a ele, com tudo o
que o Mac escreveu tal como estava. Cada alteração ao `book.json` é feita sobre o ficheiro como está nesse momento,
com a mesma tranca que o Copista para Mac põe na pasta do livro, e gravada de uma vez.

**Como se acha o contorno, e em que difere do Mac.** Da mesma maneira: o papel é o que o tapete escuro rodeia, a
caixa dele sem a régua, sem a luz do candeeiro e sem o que estiver encostado, e a inclinação tirada dos dois lados
(`emptymat.py`, um porte do `PageLayoutDetector` do Copista para Mac, linha a linha; o `outline.py` segue o
`FrameHub` dele no contorno ao vivo e o `CapturePipeline` na página, passo a passo). Com os mesmos píxeis, a resposta
é a do Mac: os mesmos cantos, à centésima de píxel, e a mesma página. A imagem ao vivo é descodificada a um quarto do
tamanho e amostrada onde o Mac amostra a inteira (blocos de 15 × 15 píxeis), e o contorno fica quieto dentro dos 0,8 %
do Mac. Três coisas vieram com o Copista para Mac 0.2.4, foram escritas primeiro para ele e estão aqui portadas tal
e qual: uma capa muito rodada mede-se
pelos seus próprios lados (nenhuma linha da caixa direita fica coberta a três quartos, e uma capa a 20° passava por
mesa vazia); uma capa inclinada com a luz do candeeiro junta é o papel achado acima dessa luz (as linhas inteiras só
tiram a luz a uma capa direita); e os copos de vidro pousados nas bordas das páginas já não fazem passar por régua as
linhas do próprio livro acima ou abaixo deles (um livro aberto perdia os números das páginas e a primeira linha).
Há um passo que não se pode portar: onde o Mac não acha papel dessa maneira e o
tapete não está vazio (uma capa escura de mais para ela, um livrinho com menos de 3 % da imagem), pede os cantos do
documento ao Vision da Apple e leva os lados dele à borda do papel. Aqui, no lugar do Vision, fica a caixa mais
pequena à volta da maior região acima do nível que melhor separa em dois os cinzentos da imagem, ou, para uma capa
escura na luz do candeeiro, o livro que o teste do tapete vazio achou, dentro dos seus lados nítidos; os lados são
depois levados à borda como o Mac leva os do Vision (`QuadRefiner`, portado).

## Para testes e scripts

- Com a janela aberta, o `SIGUSR1` tira uma fotografia e o `SIGUSR2` liga ou desliga o Auto, como o disparador e a
  tecla Auto: `pkill -USR1 -f 'python3? .*copista_mini\.py'`. (Antes de a janela abrir, qualquer dos dois fecha a
  app.)
- `COPISTA_MINI_SCHEME=light` ou `dark` força um dos dois.
- `COPISTA_MINI_SNAPSHOT=ficheiro.png`, e depois `SIGHUP`, grava a janela tal como o GTK a desenha, ao dobro do
  tamanho.

O Auto está em `autocapture.py` e a procura do papel em `emptymat.py`, que só precisam do NumPy. Têm um teste
próprio, com páginas, mãos, capas, mudanças de luz e o tapete vazio simulados, e as imagens do próprio teste do
tapete vazio do Copista para Mac; precisa do NumPy e do Pillow, e de nenhum scanner nem ecrã:

```sh
python3 test_auto.py              # um livro aberto simulado num tapete escuro
python3 test_auto.py PASTA        # três fotogramas verdadeiros seguidos, 0001.jpg a 0003.jpg, com um livro no sítio
```

Mostra cada caso e acaba com «24 of 24 as expected»; sai com 0 quando todos passam.

O contorno, a página endireitada e o livro em disco têm o deles, também sem scanner nem ecrã:

```sh
python3 test_outline.py           # acaba com «171 of 171 as expected»
python3 test_outline.py PASTA     # também o que a PASTA tiver: as respostas do Copista para Mac nas imagens cinzentas
                                  # que ele analisou (mac-*.json e os .pgm), fotografias verdadeiras (answers.json)
```

Faz as imagens dos próprios testes do Copista para Mac, píxel a píxel, e compara os cantos achados aqui com os
cantos por onde o Copista para Mac corta cada uma (`test_outline_mac.json`, escrito num Mac por
`python3 test_outline.py --mac /caminho/para/copista-cli`), a menos de um píxel da imagem em que a procura corre;
depois o tamanho da página contra o da página do Mac, uma perspectiva conhecida desfeita, as bordas limpas, o
contorno ao vivo quieto por cima do ruído, e a pasta do livro e o `book.json`, com um livro escrito pelo Mac
alterado sem perder nada. As tolerâncias e as razões delas estão no princípio do ficheiro.

## Ficheiros

- `copista_mini.py`: a app.
- `autocapture.py`: o Auto, quando tirar uma fotografia.
- `emptymat.py`: a procura do papel no tapete, e se o tapete está vazio, as do Copista para Mac.
- `outline.py`: o contorno do papel, ao vivo e na fotografia, e a página endireitada por ele.
- `book.py`: um livro em disco, como o Copista para Mac o guarda.
- `pages.py`: da fotografia à página dela no livro, fora do fio da imagem ao vivo.
- `awake.py`: quando a sessão fica acordada (sem protector de ecrã nem bloqueio), e quando é largada.
- `test_auto.py`: o teste do Auto e do tapete vazio.
- `test_awake.py`: o teste de quando a sessão fica acordada, num relógio simulado (`python3 test_awake.py`).
- `test_outline.py`, `test_outline_mac.json`: o teste do contorno, da página e do livro, e as respostas do Copista
  para Mac para ele.
- `install.sh`, `copista-mini.desktop`, `copista-mini.svg`: a instalação para um utilizador, a entrada do menu, o
  ícone.
- `shutter.wav`: o som do disparador, o mesmo do Copista para Mac.

## Licença

MIT: ver [LICENSE](LICENSE).
