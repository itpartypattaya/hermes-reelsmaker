// Everything the Studio says. Every key is in both languages: studio/tests/strings.test.js checks it.
export const STRINGS = {
  en: {
    studio: 'Reel Studio', reel: id => `Reel ${id}`, otherReels: name => `${name}, other reels`, who: 'Who edits', auto: 'Auto', manual: 'By hand',
    tabEdit: 'Progress', tabTracks: 'Tracks', tabText: 'Captions', tabBrief: 'Instruction', tabFiles: 'Files',
    versions: (project, video) => `project ${project} · video ${video}`, noVideo: '–', version: rev => `version ${rev}`,
    open: 'Open in the Studio', draftReel: 'Draft',
    // states
    empty: 'No reels yet', noFiles: 'Waiting for files', waiting: 'Waiting for the instruction', assembled: 'Cut chosen, no draft yet', fetch: 'Downloading by the link', transcribe: 'Listening to the speech', work: 'The agent is editing',
    thinking: 'The agent is working', draft: 'Draft is ready', stale: 'Edits newer than the video', newFont: 'The draft is without the new font', renderFinal: 'Making the final', renderDraft: 'Updating the draft', final: 'Final is ready',
    error: 'The work has stopped', offline: 'No connection to the agent', loading: 'Opening…',
    emptyTitle: 'Send videos, get a reel', emptyText: 'Several videos, photos and a few words on how to edit. Frames appear here as soon as the work starts.',
    emptyPrivacy: 'The transcript and the frames shown are read by the model you connected to Hermes.',
    waitingTitle: 'The files are here', waitingText: 'Write in the chat what the reel should be: what goes first, what to cut, how long.',
    assembledText: 'The agent has chosen the clips. The draft shows them with captions and sound.', makeDraft: 'Make the draft',
    renderNote: 'You can close the Studio, the work goes on.', finalNote: 'If you change something, the final has to be made again.', finalSize: (length, size) => `1080×1920 · ${length} · ${size}`,
    staleNote: 'Captions, titles and the order of clips are already new. Inserts, camera and sound change after an update. A new colour shows on a pause, and in motion after an update.', newFontNote: 'The font is here. The draft was made before it: update it, and every letter will be there.', update: 'Update the draft',
    offlineNote: 'Showing the last thing that came. If something was being made, it goes on at the agent. Connecting again…', reconnect: 'Connect now',
    enable: 'Turn the plugin on for this agent, then open the Studio again.', again: 'Try again', askAgent: 'Ask the agent',
    errors: { not_found: 'This reel has been deleted', server: 'An error on the agent’s side', no_model: 'A speech model is needed', not_yet: 'This version cannot draw that yet', bad_file: 'The file cannot be read', broken: 'The project cannot be read', unknown_schema: 'Hermes has to be restarted', no_libraries: 'The media libraries are not here yet', little_memory: 'Too little free memory' },
    setup: 'Installing the libraries', setupTitle: 'Getting ready to work with video', setupLibraries: 'Media libraries, about 450 MB.', setupModel: 'The model that turns Russian and English speech into words, 40 MB, and one that finds faces, 0.2 MB. Another language needs a larger one: the agent asks about it when it meets one.', setupFont: 'Noto Sans, a font for the characters that the reel has and Inter lacks.', setupNote: 'This happens once. You can close the Studio.', install: 'Install',
    newerText: 'The plugin was updated, and Hermes still runs the old one. The reel is whole.',
    brokenText: 'Its versions are kept. Ask the agent to recover the reel.',
    phases: { empty: 'waits for files', setup: 'in work', fetch: 'in work', waiting: 'waits', transcribe: 'in work', work: 'in work', render: 'in work', draft: 'draft', stale: 'draft', final: 'final', error: 'stopped', broken: 'damaged', newer: 'restart Hermes' },
    // steps
    stepOf: (n, of) => `step ${n} of ${of}`, steps: { ...['Files taken', 'Speech to text', 'Choosing the cut', 'Drawing the picture', 'Sound', 'Draft'] },
    now: { ...['Taking the files', 'Listening to the speech', 'Choosing what stays', 'Drawing the picture', 'Levelling the sound', 'Finishing the draft'] },
    firstFrames: 'The first frames appear when the speech is read.', fresh: 'new', seconds: n => `${n} s`, percent: n => `${n} %`,
    // auto
    before: 'before', after: 'after', frames: 'Frames', totals: (length, cut) => `${length} s, cut out ${cut} s`, yourInstruction: 'Your instruction', doneOf: (a, b) => `${a} of ${b}`, unclear: n => `not understood: ${n}`, points: 'Tasks',
    moreDone: n => `Done: ${n} more`, hideDone: 'Hide what is done', history: 'Versions', byAgent: 'agent', byPerson: 'you', play: 'Play', pause: 'Pause', position: 'Place in the reel', goTo: time => `Go to ${time}`, videoLoading: n => `Video ${n} %`,
    findings: 'Look before you show it', cover: 'Cover', coverNote: 'A separate picture for the feed.', downloadCover: 'Download the cover',
    littleMemory: 'There is too little free memory for the speech model. Close other programs, a browser first, or ask the agent what else can be done.',
    found: {
      number: what => `The number ${what} is on the screen, and neither the speech nor the instruction says it.`, twice: what => `“${what}” is said twice in a row where two clips meet.`, too_short: () => 'The text leaves before it can be read.',
      on_face: () => 'A text lies on a face.', under_buttons: () => 'A text goes under the buttons of the app.', pale: () => 'The text is hard to read: its colour is too close to the plate.', no_letter: what => `The font has no ${what}: these letters look different.`, other_writing: what => `The font has no ${what}: they are drawn with whatever font that machine has. A fitting one can be downloaded, ask in the chat.`,
      no_face: () => 'No face was found, the camera moves to the middle.', no_sound: () => 'The sound of this insert was asked for, and its film has none.', people: what => `${what} people in the picture: the camera keeps all of them.`, one_of_two: () => 'Two people do not fit into the picture together: the larger one is shown. Tell the agent who speaks where.', no_face_model: () => 'Faces were not looked for: check that no title covers one.',
      forbidden: what => `“${what}”: the brand does not say this.`, brand: () => 'The brand cannot be read, the reel is drawn without it.', music_again: () => 'The music is shorter than the reel and begins anew.', music_late: () => 'The music begins after the end of the reel.',
      dark: () => 'The picture is dark. If it is not meant so, make it brighter under Colour.', yellow: () => 'The picture is very yellow. If it is not meant so, make it colder under Colour.', green: () => 'The picture is green. Move the tint to pink under Colour.', pink: () => 'The picture is pink. Move the tint to green under Colour.', no_light: () => 'The colour of this film could not be measured, so Auto does nothing there. The knobs work.', auto_nothing: () => 'Auto has found nothing to correct. It leaves a blue light alone: add warmth by the slider.'
    },
    noChanges: 'First version',
    // buttons
    stop: 'Stop', cancel: 'Cancel', undo: 'Undo', undoEdit: 'Undo the edit', makeFinal: 'Make the final', download: 'Download the reel', downloading: n => `Downloading ${n} %`,
    // manual
    tracks: { clips: 'Clips', scenes: 'Titles', inserts: 'Inserts', text: 'Captions', voice: 'Sound', music: 'Music' }, clip: n => `Clip ${n}`, insert: n => `Insert ${n}`, card: 'Final card',
    scenes: { hook: 'Hook', cta: 'Card', title: 'Title' }, scene: 'Title', music: 'Music', cutPiece: n => `Cut out ${n} s`, pausePiece: n => `Pause ${n} s`,
    move: 'Edit it yourself', moveText: 'Drag clips and inserts along the tracks. Press one to trim or cut it. A dotted line with a point: something was cut here and can be returned.',
    lookOnly: 'View only', lockedWork: 'While work goes on, the tracks only show the reel.', lockedOffline: 'Without the agent you can look, but not edit.', lockedEmpty: 'The tracks fill when the agent has chosen the clips.',
    begin: 'Beginning', end: 'End', startLater: 'Start later', startEarlier: 'Start earlier', endEarlier: 'End earlier', endLater: 'End later', earlier: 'Move earlier', later: 'Move later',
    colour: 'Colour', colourAll: 'Colour of the whole reel', colourAsFilmed: 'As filmed', colourAsReel: 'As the whole reel',
    tones: { auto: 'Auto', warmth: 'Warmth', tint: 'Tint, green to pink', saturation: 'Saturation', brightness: 'Brightness', contrast: 'Contrast' },
    cut: 'Cut out', restore: 'Return', level: 'Level', db: n => `${n} dB`, holds: said => `Holds on to the words “${said}”`, holdsFrames: 'Holds on to a silent shot', afterReel: 'after the last clip', write: 'Write to the agent',
    smaller: 'Smaller', larger: 'Larger', lastOne: 'The only clip cannot be cut out.',
    hintAfter: (name, said) => `${name}: after “${said}”`, hintFirst: name => `${name}: to the beginning`, hintLength: (name, n) => `${name}: ${n} s`, hintWord: (name, said) => `${name}: on the word “${said}”`, hintTime: (name, time) => `${name}: from ${time}`,
    fileNumber: n => `file ${n}`, comesIn: time => `from ${time}`, noMusic: 'Take out',
    why: { retake: 'first take', pause: 'pause', words: 'spare words' }, saving: 'Saving…',
    // changes, by the name of the edit
    did: {
      cut: said => (said ? `Cut out “${said}”` : 'A clip cut out'), restore: said => (said ? `Returned “${said}”` : 'A clip returned'), join: () => 'A pause returned', tighten: () => 'Pauses shortened',
      move: () => 'A clip moved', trim: () => 'An edge trimmed', look: () => 'Camera or look of a clip changed', add_clip: () => 'A clip added', caption: said => `Captions: “${said}”`, add_scene: said => `Title added: “${said}”`, change_scene: said => `Title changed: “${said}”`,
      remove_scene: () => 'Title removed', add_insert: () => 'Insert added', change_insert: () => 'Insert changed', remove_insert: () => 'Insert removed', set: () => 'Settings of the reel changed', undo: said => `Undone, as in version ${said}`
    },
    captionsHidden: 'Captions hidden', captionsHeard: 'Captions as they were heard again', musicFrom: time => `Music from ${time}`, musicAdded: 'Music added', musicGone: 'Music taken out', coverChanged: 'Cover changed', colourOfReel: 'Colour of the reel changed', colourOfOne: 'Colour of one piece changed', colourGone: 'Colour of the reel as filmed', markOn: 'The spoken word is marked', markOff: 'The spoken word is not marked', accentOn: 'Accent in the hook is on', accentOff: 'Accent in the hook is off', namesOwn: 'Names are written as their owners write them', namesRussian: 'Names are written in Russian letters', namesHeard: 'Names are written as they were heard', brandChanged: 'Look of the reel changed',
    musicLevel: n => `Music: ${n} dB`,
    notes: {
      left: () => 'What stood on this place left the reel with it and returns with it.', returned: () => 'What stood on this place is in the reel again.', shorter: () => 'What stands on this phrase got shorter.', longer: () => 'What stands on this phrase got longer.',
      word_clipped: said => `The edge cuts into the words “${said}”.`, word_let_in: said => `The edge lets in other words: “${said}”.`, caption_lost: () => 'A caption fix was removed: its words are on both sides of the cut.', also_in: () => 'The same words are still said in another place.', empty: () => 'The reel is empty now.', own_color: () => 'Clips and inserts with a colour of their own keep it.'
    },
    refused: {
      not_opened: () => 'The file came whole but does not open: it is damaged, or there is no picture and no sound in it. Check whether it plays on your computer.',
      conflict: rev => `The reel has changed meanwhile, here is version ${rev}. Your edit was not made: repeat it if it still makes sense.`, working: () => 'Work on the reel is going on, the edit was not made.', busy: () => 'The reel is being saved by someone else, try once more.',
      no_libraries: () => 'Video needs its libraries, about 450 MB from pypi.org, and two models: one turns Russian and English speech into words, 40 MB from raw.githubusercontent.com, the other finds faces, 0.2 MB from media.githubusercontent.com. All once.', no_space: () => 'There is not enough free space where the agent works.', slow: () => 'The file has come whole, but the agent’s machine had no time to take it in. Choose it again later: it will not be sent anew.', server: () => 'An error happened on the agent’s side. What was sent is kept: choose the file again, and it goes on from there.', unreadable: () => 'The file cannot be read from the disk any more. Choose it again.', bad_file: () => 'This file does not fit: a video, a photo or music is needed.', gone: () => 'The file is no longer there, opening the new one.', refused: () => 'The edit cannot be made there. The reel is as it was.', other: () => 'It did not work. The reel is as it was.'
    },
    linkFailed: 'The file did not download', linkNext: 'Send another link in the chat, or add the file here.', noLibrariesNext: 'Files can be added right away: they wait for the libraries.', emptyFile: name => `The file “${name}” is empty, there is nothing in it. Choose another copy.`,
    links: {
      missing: 'There is nothing under this link: the file was deleted or the access was closed.', private: 'The disk does not give this file. Open the access for everybody who has the link.', folder: 'The link leads to a folder. Share the file itself.', address: 'The plugin cannot use this address.', page: 'The disk gives a web page instead of the file. Try another disk.',
      quota: 'The disk has given this file too often and lets nobody have it for now. Upload another copy or use another disk.', too_big: 'The file is too large to take by a link.', no_space: 'There is not enough space on the disk where the agent works.', size: 'The file came damaged or not whole.', bad_file: 'What is under the link does not open as a video, a photo or music.', stale: 'The disk has cut the download off, and its address is no longer valid.', lost: 'The connection with the disk keeps breaking. What has come is kept.'
    },
    stumbled: 'The agent’s side broke over a piece of the file. It is tried again.', serverNote: 'The agent is there, but an error happened on its side. If it does not pass, restart Hermes.', serverEdit: 'The agent is there, but an error happened on its side. Look on the screen whether the edit was made.', videoFailed: 'The video did not load: an error happened on the agent’s side.', fontsFailed: 'The fonts did not load: an error happened on the agent’s side. Captions and titles are not drawn.', goneText: 'It was deleted together with its copies of the files. Your own files are safe.', toOthers: 'Show the other reels',
    lostAnswer: 'The connection broke during the edit. Check on the screen whether it was made.', otherReel: name => `The agent is working on another reel: ${name}`, show: 'Show', close: 'Close',
    noChat: 'Open a chat next to the Studio and press once more.', busyAgent: 'The agent is answering in the chat, the tracks are closed meanwhile.',
    // captions
    readFirst: 'Read it before the final.', readDone: 'The final has these captions.', doubts: n => `Underlined are the words to check first: ${n}. There may be mistakes in others too.`, noDoubts: 'No word is marked, and there may still be mistakes: check names and numbers.', nextDoubt: 'Show the next one', hideCuts: 'Hide what was cut', showCuts: 'Show what was cut',
    unsure: 'This may be another word. Listen to it.', otherwise: said => `Instead of “${said.heard}” a second model heard “${said.other}”. Listen who is right.`, takeOther: 'Take the second one', listen: 'Listen', fixInChat: 'Fix it in the chat', noWords: 'no words', hiddenHere: 'captions hidden', showAgain: 'Show them again', textLater: 'The text appears when the speech is read.', fixWord: said => `fix the caption “${said}”: `, heardAs: said => `Heard: “${said}”.`, asHeard: 'As it was heard',
    // instruction
    noBrief: 'There is no instruction yet. Write in the chat what the reel should be.', notUnderstood: 'It is not a part of any task. Answer in the chat what is meant.', checkYourself: 'Code cannot check this, look yourself.', recheck: 'Changed after an edit, being checked again.', todo: 'Not done yet.', failed: 'It did not work out.',
    // files
    drop: 'Drop videos, photos and music here', choose: 'Choose files', bigFiles: 'Large files are fine. Or send a link to a cloud in the chat.', numbers: 'The numbers do not change: “the third one first” works in the chat.', heard: { silence: 'No speech in it.', unclear: 'Somebody speaks, but not a word was made out. Say in the chat what is said there, or which language it is.' }, video: 'Video', photo: 'Photo', dropFirst: 'Drop files here or attach them in the chat',
    uploading: (have, size, left) => `${have} of ${size} MB${left ? `, ${left} left` : ''}`, minutes: n => (n < 1 ? 'less than a minute' : `about ${Math.round(n)} min`), broken: 'The connection broke. It goes on from this place by itself.', paused: 'Paused. It goes on from this place.', reading: 'Reading the file', libraries: 'Waits until the libraries are installed, then goes by itself.', checking: 'Checking that the file came whole',
    pauseUpload: 'Pause', resume: 'Go on', drop_it: 'Do not upload', taken: n => `Taken as number ${n}. Write in the chat what to do with it.`, known: n => `This file is here already, number ${n}.`, damaged: 'The file came damaged. Send it again.', mb: n => `${n} MB`
  },
  ru: {
    studio: 'Студия', reel: id => `Ролик ${id}`, otherReels: name => `${name}, другие ролики`, who: 'Кто монтирует', auto: 'Авто', manual: 'Вручную',
    tabEdit: 'Ход', tabTracks: 'Дорожки', tabText: 'Субтитры', tabBrief: 'Инструкция', tabFiles: 'Файлы',
    versions: (project, video) => `проект ${project} · видео ${video}`, noVideo: '–', version: rev => `версия ${rev}`,
    open: 'Открыть в Студии', draftReel: 'Черновик',
    empty: 'Роликов пока нет', noFiles: 'Жду файлы', waiting: 'Жду инструкцию', assembled: 'Монтаж выбран, черновика ещё нет', fetch: 'Скачиваю по ссылке', transcribe: 'Расшифровываю речь', work: 'Агент монтирует',
    thinking: 'Агент работает', draft: 'Черновик готов', stale: 'Правки новее видео', newFont: 'Черновик ещё без нового шрифта', renderFinal: 'Собираю финал', renderDraft: 'Обновляю черновик', final: 'Финал готов',
    error: 'Работа остановилась', offline: 'Нет связи с агентом', loading: 'Открываю…',
    emptyTitle: 'Пришли видео, соберу ролик', emptyText: 'Можно несколько видео, фото и пару слов, как монтировать. Кадры появятся здесь сразу, как только начну.',
    emptyPrivacy: 'Расшифровку и показанные кадры читает модель, которую ты подключил к Hermes.',
    waitingTitle: 'Файлы на месте', waitingText: 'Напиши в чате, каким должен быть ролик: что поставить первым, что убрать, какой длины.',
    assembledText: 'Агент выбрал куски. Черновик покажет их с субтитрами и звуком.', makeDraft: 'Собрать черновик',
    renderNote: 'Студию можно закрыть, сборка не остановится.', finalNote: 'Если что-то поменяешь, финал нужно будет собрать заново.', finalSize: (length, size) => `1080×1920 · ${length} · ${size}`,
    staleNote: 'Субтитры, титры и порядок кусков уже новые. Вставки, камера и звук обновятся после пересборки. Новый цвет виден на паузе, а в движении — после обновления.', newFontNote: 'Шрифт загружен, а черновик собран до него. Обнови черновик, и все буквы встанут на место.', update: 'Обновить черновик',
    offlineNote: 'Показываю последнее, что успел загрузить. Если шла сборка, она продолжается у агента. Подключаюсь снова…', reconnect: 'Подключиться сейчас',
    enable: 'Включи плагин для этого агента и открой Студию снова.', again: 'Повторить', askAgent: 'Спросить агента',
    errors: { not_found: 'Этот ролик удалён', server: 'Ошибка на стороне агента', no_model: 'Нужна модель для расшифровки речи', not_yet: 'Такое эта версия рисовать ещё не умеет', bad_file: 'Файл не читается', broken: 'Проект не читается', unknown_schema: 'Нужно перезапустить Hermes', no_libraries: 'Нет библиотек для видео', little_memory: 'Мало свободной памяти' },
    setup: 'Ставлю библиотеки', setupTitle: 'Готовлюсь работать с видео', setupLibraries: 'Библиотеки для видео, около 450 МБ.', setupModel: 'Модель, которая превращает русскую и английскую речь в текст, 40 МБ, и модель, которая находит лица, 0,2 МБ. Для другого языка нужна модель побольше: агент спросит, когда встретит его.', setupFont: 'Шрифт Noto Sans для знаков, которые есть в ролике и которых нет в Inter.', setupNote: 'Это делается один раз. Студию можно закрыть.', install: 'Поставить',
    phases: { empty: 'ждёт файлы', setup: 'в работе', fetch: 'в работе', waiting: 'ждёт', transcribe: 'в работе', work: 'в работе', render: 'в работе', draft: 'черновик', stale: 'черновик', final: 'финал', error: 'остановлен', broken: 'повреждён', newer: 'перезапусти Hermes' },
    newerText: 'Плагин обновился, а Hermes ещё работает со старым. С роликом всё в порядке.',
    brokenText: 'Его версии сохранены. Попроси агента восстановить ролик.',
    stepOf: (n, of) => `шаг ${n} из ${of}`, steps: { ...['Файлы приняты', 'Речь в текст', 'Выбор кусков', 'Картинка', 'Звук', 'Черновик'] },
    now: { ...['Принимаю файлы', 'Расшифровываю речь', 'Выбираю, что оставить', 'Рисую картинку', 'Выравниваю звук', 'Заканчиваю черновик'] },
    firstFrames: 'Первые кадры появятся, когда закончу расшифровку.', fresh: 'новый', seconds: n => `${n} с`, percent: n => `${n} %`,
    before: 'было', after: 'стало', frames: 'Кадры', totals: (length, cut) => `${length} с, вырезано ${cut} с`, yourInstruction: 'Твоя инструкция', doneOf: (a, b) => `${a} из ${b}`, unclear: n => `не понято: ${n}`, points: 'Пункты',
    moreDone: n => `Сделано ещё ${n}`, hideDone: 'Свернуть сделанное', history: 'Версии', byAgent: 'агент', byPerson: 'ты', play: 'Играть', pause: 'Пауза', position: 'Место в ролике', goTo: time => `Перейти к ${time}`, videoLoading: n => `Видео ${n} %`,
    findings: 'Проверь до показа', cover: 'Обложка', coverNote: 'Отдельная картинка для ленты.', downloadCover: 'Скачать обложку',
    littleMemory: 'Для модели речи мало свободной памяти. Закрой другие программы, браузер первым, или спроси агента, что ещё можно сделать.',
    found: {
      number: what => `На экране число ${what}, а в речи и в инструкции его нет.`, twice: what => `На стыке кусков дважды подряд звучит «${what}».`, too_short: () => 'Текст уходит раньше, чем его успеют прочитать.',
      on_face: () => 'Текст лежит на лице.', under_buttons: () => 'Текст уходит под кнопки приложения.', pale: () => 'Текст плохо видно: его цвет слишком близок к плашке.', no_letter: what => `В шрифте нет ${what}: эти знаки выглядят иначе.`, other_writing: what => `В шрифте нет ${what}: их рисует случайный шрифт того компьютера. Подходящий можно скачать, спроси в чате.`,
      no_face: () => 'Лицо не нашлось, камера наезжает на середину.', no_sound: () => 'У вставки включён звук, но в её видео звука нет.', people: what => `В кадре людей: ${what}, камера держит всех.`, one_of_two: () => 'Двое не помещаются в кадр вместе, показан тот, кто крупнее. Напиши агенту, кто где говорит.', no_face_model: () => 'Лица не искали: проверь, не закрывает ли их текст.',
      forbidden: what => `«${what}»: бренд так не говорит.`, brand: () => 'Бренд не читается, ролик нарисован без него.', music_again: () => 'Музыка короче ролика и начинается заново.', music_late: () => 'Музыка вступает после конца ролика.',
      dark: () => 'Картинка тёмная. Если так не задумано, добавь яркости в блоке «Цвет».', yellow: () => 'Картинка сильно жёлтая. Если так не задумано, убавь теплоту в блоке «Цвет».', green: () => 'Картинка зелёная. Сдвинь оттенок к розовому в блоке «Цвет».', pink: () => 'Картинка розовая. Сдвинь оттенок к зелёному в блоке «Цвет».', no_light: () => 'Цвет этого видео измерить не удалось, «Авто» на нём не работает. Ползунки работают.', auto_nothing: () => '«Авто» не нашло, что исправить. Синий свет оно не трогает: добавь теплоты ползунком.'
    },
    noChanges: 'Первая версия',
    stop: 'Остановить', cancel: 'Отменить сборку', undo: 'Отменить', undoEdit: 'Отменить правку', makeFinal: 'Сделать финал', download: 'Скачать ролик', downloading: n => `Скачиваю ${n} %`,
    tracks: { clips: 'Куски', scenes: 'Сцены', inserts: 'Вставки', text: 'Субтитры', voice: 'Звук', music: 'Музыка' }, clip: n => `Кусок ${n}`, insert: n => `Вставка ${n}`, card: 'Финальная карточка',
    scenes: { hook: 'Хук', cta: 'Карточка', title: 'Подпись' }, scene: 'Сцена', music: 'Музыка', cutPiece: n => `Вырезано ${n} с`, pausePiece: n => `Пауза ${n} с`,
    move: 'Двигай сам', moveText: 'Тяни куски и вставки по дорожкам. Нажми на любой, чтобы подрезать или вырезать. Точка с пунктиром: здесь вырезано, можно вернуть.',
    lookOnly: 'Только просмотр', lockedWork: 'Пока идёт работа, дорожки только показывают монтаж.', lockedOffline: 'Без связи с агентом править нельзя, но посмотреть можно.', lockedEmpty: 'Дорожки заполнятся, когда агент выберет куски.',
    begin: 'Начало', end: 'Конец', startLater: 'Начать позже', startEarlier: 'Начать раньше', endEarlier: 'Закончить раньше', endLater: 'Закончить позже', earlier: 'Переставить раньше', later: 'Переставить позже',
    colour: 'Цвет', colourAll: 'Цвет всего ролика', colourAsFilmed: 'Как снято', colourAsReel: 'Как у всего ролика',
    tones: { auto: 'Авто', warmth: 'Теплота', tint: 'Оттенок, зелёный — розовый', saturation: 'Насыщенность', brightness: 'Яркость', contrast: 'Контраст' },
    cut: 'Вырезать', restore: 'Вернуть', level: 'Громкость', db: n => `${n} дБ`, holds: said => `Держится за слова «${said}»`, holdsFrames: 'Держится за кадр без речи', afterReel: 'после последнего куска', write: 'Написать агенту',
    smaller: 'Мельче', larger: 'Крупнее', lastOne: 'Единственный кусок вырезать нельзя.',
    hintAfter: (name, said) => `${name} встанет после «${said}»`, hintFirst: name => `${name} встанет в начало`, hintLength: (name, n) => `${name}: ${n} с`, hintWord: (name, said) => `${name} встанет на слово «${said}»`, hintTime: (name, time) => `${name} встанет на ${time}`,
    fileNumber: n => `файл ${n}`, comesIn: time => `с ${time}`, noMusic: 'Убрать',
    why: { retake: 'дубль', pause: 'пауза', words: 'лишние слова' }, saving: 'Сохраняю…',
    did: {
      cut: said => (said ? `Вырезано «${said}»` : 'Вырезан кусок'), restore: said => (said ? `Возвращено «${said}»` : 'Кусок возвращён'), join: () => 'Пауза возвращена', tighten: () => 'Паузы сокращены',
      move: () => 'Кусок переставлен', trim: () => 'Край подрезан', look: () => 'Изменена камера или вид куска', add_clip: () => 'Добавлен кусок', caption: said => `Субтитры: «${said}»`, add_scene: said => `Добавлен титр «${said}»`, change_scene: said => `Изменён титр «${said}»`,
      remove_scene: () => 'Титр убран', add_insert: () => 'Добавлена вставка', change_insert: () => 'Вставка изменена', remove_insert: () => 'Вставка убрана', set: () => 'Изменены настройки ролика', undo: said => `Отменено, снова как в версии ${said}`
    },
    captionsHidden: 'Субтитры убраны', captionsHeard: 'Субтитры снова как услышаны', musicFrom: time => `Музыка с ${time}`, musicAdded: 'Добавлена музыка', musicGone: 'Музыка убрана', coverChanged: 'Изменена обложка', colourOfReel: 'Изменён цвет ролика', colourOfOne: 'Изменён цвет куска', colourGone: 'Цвет ролика снова как снято', markOn: 'Подсветка слова включена', markOff: 'Подсветка слова выключена', accentOn: 'Акцент в хуке включён', accentOff: 'Акцент в хуке выключен', namesOwn: 'Названия пишутся официально', namesRussian: 'Названия пишутся по-русски', namesHeard: 'Названия пишутся как услышаны', brandChanged: 'Изменён вид ролика',
    musicLevel: n => `Музыка: ${n} дБ`,
    notes: {
      left: () => 'То, что стояло на этом месте, ушло вместе с ним и вернётся вместе с ним.', returned: () => 'То, что стояло на этом месте, снова в ролике.', shorter: () => 'То, что держится за эту фразу, стало короче.', longer: () => 'То, что держится за эту фразу, стало длиннее.',
      word_clipped: said => `Край задевает слова «${said}».`, word_let_in: said => `Край впускает чужие слова: «${said}».`, caption_lost: () => 'Правка субтитров снята: её слова оказались по обе стороны разреза.', also_in: () => 'Те же слова ещё звучат в другом месте.', empty: () => 'Ролик теперь пустой.', own_color: () => 'Куски и вставки со своим цветом остались при нём.'
    },
    refused: {
      not_opened: () => 'Файл дошёл целиком, но не открывается: он повреждён или в нём нет ни картинки, ни звука. Проверь, играет ли он у тебя.',
      conflict: rev => `Ролик успел измениться, показываю версию ${rev}. Твоя правка не сделана: повтори её, если она ещё нужна.`, working: () => 'Идёт работа над роликом, правка не сделана.', busy: () => 'Ролик сейчас сохраняет кто-то ещё, попробуй ещё раз.',
      no_libraries: () => 'Сначала нужны библиотеки для видео, около 450 МБ с pypi.org, и две модели: одна превращает русскую и английскую речь в текст, 40 МБ с raw.githubusercontent.com, другая находит лица, 0,2 МБ с media.githubusercontent.com. Всё это один раз.', no_space: () => 'Там, где работает агент, не хватает места на диске.', slow: () => 'Файл дошёл целиком, но компьютер агента не успел его принять. Выбери его ещё раз позже: заново он не отправится.', server: () => 'Ошибка на стороне агента. Отправленное сохранено: выбери файл ещё раз, и загрузка пойдёт дальше.', unreadable: () => 'Файл больше не читается с диска. Выбери его ещё раз.', bad_file: () => 'Такой файл не подходит: нужно видео, фото или музыка.', gone: () => 'Этого файла уже нет, открываю новый.', refused: () => 'Сюда так не поставить. Ролик остался как был.', other: () => 'Не получилось. Ролик остался как был.'
    },
    linkFailed: 'Файл по ссылке не скачался', linkNext: 'Пришли в чат другую ссылку или добавь файл здесь.', noLibrariesNext: 'Файлы можно добавить сразу: они подождут библиотеки.', emptyFile: name => `Файл «${name}» пустой, в нём ничего нет. Выбери другую копию.`,
    links: {
      missing: 'По этой ссылке ничего нет: файл удалён или доступ закрыт.', private: 'Диск не отдаёт этот файл. Открой доступ всем, у кого есть ссылка.', folder: 'Ссылка ведёт на папку. Поделись самим файлом.', address: 'Такой адрес плагин открыть не может.', page: 'Диск отдаёт страницу вместо файла. Попробуй другой диск.',
      quota: 'Этот файл скачивали слишком часто, и диск пока никому его не отдаёт. Загрузи другую копию или возьми другой диск.', too_big: 'Файл слишком большой, чтобы брать его по ссылке.', no_space: 'Там, где работает агент, не хватает места на диске.', size: 'Файл дошёл повреждённым или не целиком.', bad_file: 'То, что лежит по ссылке, не открывается как видео, фото или музыка.', stale: 'Диск прервал скачивание, и адрес файла больше не действует.', lost: 'Связь с диском всё время рвётся. Что успело прийти, сохранено.'
    },
    stumbled: 'У агента произошла ошибка на куске файла. Пробую ещё раз.', serverNote: 'Агент на связи, но у него произошла ошибка. Если не пройдёт, перезапусти Hermes.', serverEdit: 'Агент на связи, но у него произошла ошибка. Проверь на экране, сделана ли правка.', videoFailed: 'Видео не загрузилось: ошибка на стороне агента.', fontsFailed: 'Шрифты не загрузились: ошибка на стороне агента. Субтитры и титры не нарисованы.', goneText: 'Он удалён вместе с копиями файлов. Твои исходники целы.', toOthers: 'Показать другие ролики',
    lostAnswer: 'Связь прервалась во время правки. Проверь на экране, сделана ли она.', otherReel: name => `Агент работает над другим роликом: ${name}`, show: 'Показать', close: 'Закрыть',
    noChat: 'Открой чат рядом со Студией и нажми ещё раз.', busyAgent: 'Агент отвечает в чате, дорожки пока закрыты.',
    readFirst: 'Прочитай до финала.', readDone: 'Финал собран с этими субтитрами.', doubts: n => `Подчёркнуты слова, которые стоит проверить первыми: ${n}. Ошибки могут быть и в других.`, noDoubts: 'Ни одно слово не отмечено, но ошибки всё равно могут быть: проверь имена и числа.', nextDoubt: 'Показать следующее', hideCuts: 'Скрыть вырезанное', showCuts: 'Показать вырезанное',
    unsure: 'Возможно, здесь другое слово. Послушай.', otherwise: said => `Вместо «${said.heard}» вторая модель услышала «${said.other}». Послушай, кто прав.`, takeOther: 'Взять второе', listen: 'Послушать', fixInChat: 'Исправить в чате', noWords: 'без слов', hiddenHere: 'субтитры убраны', showAgain: 'Вернуть субтитры', textLater: 'Текст появится, когда закончу расшифровку.', fixWord: said => `исправь в субтитрах «${said}»: `, heardAs: said => `Услышано: «${said}».`, asHeard: 'Как услышано',
    noBrief: 'Инструкции пока нет. Напиши в чате, каким должен быть ролик.', notUnderstood: 'Не попало ни в один пункт. Ответь в чате, что имелось в виду.', checkYourself: 'Кодом это не проверить, посмотри сам.', recheck: 'После правки проверяю заново.', todo: 'Ещё не сделано.', failed: 'Не вышло.',
    drop: 'Перетащи сюда видео, фото и музыку', choose: 'Выбрать файлы', bigFiles: 'Большие файлы тоже можно. Или пришли в чат ссылку на облако.', numbers: 'Номера не меняются: в чате можно писать «третье в начало».', heard: { silence: 'Без речи.', unclear: 'Кто-то говорит, но ни слова не разобрать. Напиши в чате, что там сказано или на каком языке.' }, video: 'Видео', photo: 'Фото', dropFirst: 'Перетащи файлы сюда или прикрепи в чате',
    uploading: (have, size, left) => `${have} из ${size} МБ${left ? `, осталось ${left}` : ''}`, minutes: n => (n < 1 ? 'меньше минуты' : `около ${Math.round(n)} мин`), broken: 'Связь прервалась. Продолжу с этого места сам.', paused: 'Остановлено. Продолжу с этого места.', reading: 'Читаю файл', libraries: 'Ждёт установки библиотек, потом пойдёт сам.', checking: 'Проверяю, что файл дошёл целиком',
    pauseUpload: 'Приостановить', resume: 'Продолжить', drop_it: 'Не загружать', taken: n => `Принят под номером ${n}. Напиши в чате, что с ним сделать.`, known: n => `Такой файл уже есть, номер ${n}.`, damaged: 'Файл дошёл повреждённым. Пришли его ещё раз.', mb: n => `${n} МБ`
  }
}
