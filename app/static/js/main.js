// Точка входа: вход в систему, меню по роли, тема оформления.

import { mountDirectionBar, unmountDirectionBar } from "./admin/directions.js";
import { adminHome } from "./admin/home.js";
import { peoplePage, prepPage, systemPage, testsPage } from "./admin/pages.js";
import { adminQuestions } from "./admin/questions.js";
import { adminGroupResults, studentCard } from "./admin/results.js";
import { api, clearAddress, errorBox, fill, h, openAddress, reload, render, setMenu, setUnauthorizedHandler } from "./core.js";
import { studentResults, studentTests, testScreen } from "./student.js";
import { disciplineScreen, teacherDisciplines } from "./teacher.js";

// Пункт меню: [название, экран, адрес в строке браузера (#/адрес)].
// Порядок – цикл работы кафедры: подготовить направление, наполнить банк вопросов, собрать и
// назначить тест, посмотреть результаты; люди и система – вспомогательные разделы.
const ADMIN_MENU = [
  ["Главная", adminHome, "home"],
  ["Подготовка", prepPage, "prep"],
  ["Банк вопросов", adminQuestions, "questions"],
  ["Тесты", testsPage, "tests"],
  ["Результаты", adminGroupResults, "results"],
  ["Люди", peoplePage, "people"],
  ["Настройки", systemPage, "system"],
];

const TEACHER_MENU = [["Мои дисциплины", teacherDisciplines, "disciplines"]];
const ROLE_NAMES = { admin: "администратор", teacher: "преподаватель", student: "студент" };

const STUDENT_MENU = [
  ["Мои тесты", studentTests, "tests"],
  ["Мои результаты", studentResults, "results"],
];

// Экраны с параметром в адресе: #/test/5 – прохождение теста по назначению 5,
// #/results/student/7 – карточка студента.
const ROUTES = {
  admin: { results: (param) => /^student\/\d+$/.test(param) && studentCard(Number(param.slice(8))) },
  teacher: { discipline: disciplineScreen },
  student: { test: testScreen },
};

const who = document.getElementById("who");
const directionSlot = document.getElementById("direction");

async function logout() {
  try {
    await api("/auth/logout", { method: "POST" });
  } finally {
    // После выхода следующий вошедший начинает с главной, а не с чужого экрана.
    clearAddress();
    showLogin();
  }
}

function clearHeader() {
  setMenu([]);
  fill(document.getElementById("nav"));
  unmountDirectionBar();
  fill(who);
}

function showLogin(message) {
  clearHeader();
  const err = errorBox();
  if (message) err.show(new Error(message));
  const username = h("input", { type: "text", autocomplete: "username", required: true });
  const password = h("input", { type: "password", autocomplete: "current-password", required: true });
  render(
    h(
      "form",
      {
        class: "card login",
        onsubmit: async (event) => {
          event.preventDefault();
          err.clear();
          try {
            await login(username.value, password.value);
            await start();
          } catch (e) {
            err.show(e);
          }
        },
      },
      h("h1", {}, "Вход"),
      h("label", {}, "Логин или ФИО"),
      username,
      h("label", {}, "Пароль"),
      password,
      h("div", { class: "mt-l" }, h("button", { class: "primary" }, "Войти")),
      err.el,
      h("p", { class: "muted small mt-l" },
        "Студент и ещё нет учётной записи? ",
        h("button", { type: "button", class: "link bare", onclick: showRegistration }, "Зарегистрироваться")),
    ),
  );
}

// Регистрация студента: ФИО сверяется со списком группы, пароль – свой.
async function showRegistration() {
  clearHeader();
  const err = errorBox();
  const groups = await api("/auth/groups").catch(() => []);
  const group = h("select", { required: true, "aria-label": "Группа" },
    h("option", { value: "" }, "– выберите группу –"),
    groups.map((g) => h("option", { value: g.id }, g.name)));
  const fullName = h("input", { type: "text", required: true, autocomplete: "name", "aria-label": "ФИО полностью" });
  const field = () => h("input", { type: "password", autocomplete: "new-password", required: true, minlength: 8 });
  const password = field();
  const repeat = field();
  render(
    h("form", {
      class: "card login",
      onsubmit: async (event) => {
        event.preventDefault();
        err.clear();
        if (password.value !== repeat.value) return err.show(new Error("пароли не совпадают"));
        try {
          const { username } = await api("/auth/register", {
            method: "POST",
            body: { group_id: Number(group.value), full_name: fullName.value, password: password.value },
          });
          await login(username, password.value);
          await start();
        } catch (e) {
          err.show(e);
        }
      },
    },
      h("h1", {}, "Регистрация студента"),
      h("p", { class: "muted small mt-0" }, "Выберите свою группу и введите ФИО полностью, как в списке группы. Потом входите по ФИО и этому паролю."),
      h("label", {}, "Группа"), group,
      h("label", {}, "ФИО полностью"), fullName,
      h("label", {}, "Пароль (не короче 8 символов)"), password,
      h("label", {}, "Пароль ещё раз"), repeat,
      h("div", { class: "mt-l" }, h("button", { class: "primary" }, "Зарегистрироваться")),
      err.el,
      h("p", { class: "muted small mt-l" },
        h("button", { type: "button", class: "link bare", onclick: () => showLogin() }, "← Уже есть учётная запись – войти")),
    ),
  );
}

// Сервер ставит httpOnly-cookie сессии; сам токен интерфейсу не нужен.
function login(username, password) {
  return api("/auth/token", { method: "POST", form: { username, password } });
}

// Смена пароля. Сервер завершает все сеансы, поэтому сразу входим с новым паролем.
function showPasswordChange(me, { forced }) {
  if (forced) clearHeader();
  const err = errorBox();
  const field = (autocomplete) =>
    h("input", { type: "password", autocomplete, required: true, minlength: 8 });
  const current = field("current-password");
  const next = field("new-password");
  const repeat = field("new-password");
  render(
    h("form", {
      class: "card login",
      onsubmit: async (event) => {
        event.preventDefault();
        err.clear();
        if (next.value !== repeat.value) return err.show(new Error("пароли не совпадают"));
        try {
          await api("/me/password", {
            method: "POST",
            body: { current_password: current.value, new_password: next.value },
          });
          await login(me.username, next.value);
          await start();
        } catch (e) {
          err.show(e);
        }
      },
    },
      h("h1", {}, forced ? "Задайте свой пароль" : "Смена пароля"),
      forced
        ? h("p", { class: "muted" }, "Вы вошли с временным паролем, который выдал администратор. Придумайте свой.")
        : null,
      h("label", {}, forced ? "Временный пароль" : "Текущий пароль"), current,
      h("label", {}, "Новый пароль"),
      h("p", { class: "notice mt-0" }, "Не короче 8 символов: буквы любого языка, цифры или знаки – как удобно. Без логина внутри и не из самых распространённых (12345678, qwerty123)."),
      next,
      h("label", {}, "Новый пароль ещё раз"), repeat,
      h("div", { class: "row mt-l" },
        h("button", { class: "primary" }, "Сохранить"),
        forced ? h("button", { type: "button", onclick: logout }, "Выйти") : h("button", { type: "button", onclick: start }, "Отмена"),
      ),
      err.el,
    ),
  );
}

async function start() {
  const me = await api("/auth/session").catch(() => null);
  if (!me) return showLogin();
  if (me.must_change_password) return showPasswordChange(me, { forced: true });
  fill(who,
    `${me.full_name || me.username} (${ROLE_NAMES[me.role]}) `,
    h("button", { class: "link", onclick: () => showPasswordChange(me, { forced: false }) }, "Сменить пароль"),
    h("button", { class: "link", onclick: logout }, "Выйти"),
  );
  const menu = { admin: ADMIN_MENU, teacher: TEACHER_MENU, student: STUDENT_MENU }[me.role];
  setMenu(menu, ROUTES[me.role]);
  // Направление выбирается в шапке один раз на весь кабинет администратора.
  if (me.role === "admin") await mountDirectionBar(directionSlot, reload);
  else unmountDirectionBar();
  await openAddress();
}

// --- тема оформления -----------------------------------------------------------

const THEMES = [
  ["auto", "Тема: как в системе"],
  ["light", "Тема: светлая"],
  ["dark", "Тема: тёмная"],
];
const themeButton = document.getElementById("theme");

function applyTheme(theme) {
  if (theme === "auto") delete document.documentElement.dataset.theme;
  else document.documentElement.dataset.theme = theme;
  try { localStorage.setItem("theme", theme); } catch { /* приватный режим */ }
  themeButton.textContent = THEMES.find(([t]) => t === theme)[1];
  themeButton.dataset.value = theme;
}

themeButton.addEventListener("click", () => {
  const i = THEMES.findIndex(([t]) => t === themeButton.dataset.value);
  applyTheme(THEMES[(i + 1) % THEMES.length][0]);
});
applyTheme(document.documentElement.dataset.theme || "auto");

// -------------------------------------------------------------------------------

window.addEventListener("unhandledrejection", (event) => {
  const box = errorBox();
  box.show(event.reason);
  document.getElementById("app").prepend(box.el);
});

setUnauthorizedHandler(() => showLogin("Сессия завершилась – войдите снова."));
start();
