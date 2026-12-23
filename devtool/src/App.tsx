/**
 * The contributor site: the developer documentation (#/, #/docs/<page>), the integration editor (#/editor; #/editor/new
 * starts a new integration, the old #/add leads there too) and the live preview of the repository's drivers (#/local).
 * The UI is the app's own (shared-ui), so what one sees here is what a real controller shows.
 */
import { AppBar, Autocomplete, Box, Button, IconButton, LinearProgress, MenuItem, Select, TextField, Toolbar, Tooltip,
  useColorScheme, useMediaQuery } from '@mui/material';
import DarkModeOutlined from '@mui/icons-material/DarkModeOutlined';
import LightModeOutlined from '@mui/icons-material/LightModeOutlined';
import MenuIcon from '@mui/icons-material/Menu';
import { lazy, Suspense, useEffect, useState } from 'react';
import { AppLogo, browserLanguage, I18nProvider, LANGUAGES, useI18n, useLocalized, useMessages, type Language } from '@george-home/shared-ui';
import { DocsLayout } from './docs/DocsLayout';
import { PAGES, SECTIONS } from './docs/pages';
import { T } from './docs/text';
import { devtoolMessages } from './messages';

// The editor and Python in the browser are large: they come when the editor (or the live preview) is opened, not with the documentation.
const Workbench = lazy(() => import('./editor/Workbench').then(module => ({ default: module.Workbench })));
const LivePage = lazy(() => import('./LivePage').then(module => ({ default: module.LivePage })));

const routeOf = () => window.location.hash.replace(/^#\/?/, '');

function useRoute(): [string, (target: string) => void] {
  const [route, setRoute] = useState(routeOf);
  useEffect(() => {
    const changed = () => { setRoute(routeOf()); window.scrollTo(0, 0); };
    window.addEventListener('hashchange', changed);
    return () => window.removeEventListener('hashchange', changed);
  }, []);
  return [route, target => { window.location.hash = `/${target}`; }];
}

function Search({ go }: { go: (target: string) => void }) {
  const pick = useLocalized();
  return (
    <Autocomplete size="small" sx={{ width: 200, display: { xs: 'none', sm: 'block' } }} options={PAGES} blurOnSelect clearOnBlur
      getOptionLabel={page => pick(page.title)}
      // A page is found by its title, its sections' titles and its keywords, in both languages.
      filterOptions={(pages, { inputValue }) => {
        const words = inputValue.trim().toLowerCase();
        if (!words) return pages;
        return pages.filter(page => [page.title.hu, page.title.en, ...page.toc.flatMap(item => [item.title.hu, item.title.en]),
          ...(page.keywords ?? [])].some(text => text.toLowerCase().includes(words)));
      }} groupBy={page => pick(SECTIONS.find(section => section.id === page.section)!.title)}
      onChange={(_, page) => page && go(`docs/${page.id}`)}
      renderInput={params => <TextField {...params} placeholder={pick({ hu: 'Keresés', en: 'Search' })} />} />
  );
}

function Header({ go, onMenu }: { go: (target: string) => void; onMenu: () => void }) {
  const t = useMessages(devtoolMessages);
  const pick = useLocalized();
  const { language, setLanguage } = useI18n();
  const { mode, systemMode, setMode } = useColorScheme();
  const phone = useMediaQuery('(max-width:599.95px)');
  const dark = (mode === 'system' ? systemMode : mode) === 'dark';
  return (
    <AppBar position="sticky" color="inherit" elevation={0} sx={{ borderBottom: 1, borderColor: 'divider', bgcolor: 'background.default' }}>
      <Toolbar sx={{ gap: 1 }}>
        <IconButton aria-label="menu" onClick={onMenu} sx={{ display: { md: 'none' } }}><MenuIcon /></IconButton>
        <Box component="a" href="#/" sx={{ color: 'inherit', textDecoration: 'none', mr: { xs: 0, sm: 2 } }}>
          <AppLogo size={phone ? 17 : 18} extra={phone ? undefined : <T hu="Fejlesztőknek" en="Developers" />} />
        </Box>
        <Box sx={{ display: { xs: 'none', md: 'flex' }, gap: 0.5, flex: 1 }}>
          {SECTIONS.map(section => (
            <Button key={section.id} color="inherit" onClick={() => go(`docs/${PAGES.find(page => page.section === section.id)!.id}`)}>
              {pick(section.title)}
            </Button>
          ))}
          {/* The repository's drivers live (#/local): only the local dev server serves them. */}
          {import.meta.env.DEV && (
            <Button color="inherit" onClick={() => go('local')}><T hu="Saját gépen" en="On my machine" /></Button>
          )}
        </Box>
        <Box sx={{ flex: { xs: 1, md: 'none' } }} />
        <Button color="inherit" href="https://perecix.hu/home/" sx={{ display: { xs: 'none', sm: 'inline-flex' }, flex: 'none' }}>perecix.hu</Button>
        <Search go={go} />
        <Select size="small" value={language} aria-label={t('language')} onChange={event => setLanguage(event.target.value as Language)}>
          {LANGUAGES.map(item => <MenuItem key={item.code} value={item.code}>{phone ? item.code.toUpperCase() : item.label}</MenuItem>)}
        </Select>
        <Tooltip title={t('theme')}>
          <IconButton aria-label={t('theme')} onClick={() => setMode(dark ? 'light' : 'dark')}>
            {dark ? <LightModeOutlined /> : <DarkModeOutlined />}
          </IconButton>
        </Tooltip>
      </Toolbar>
    </AppBar>
  );
}

function Site() {
  const [route, go] = useRoute();
  const [menu, setMenu] = useState(false);
  const page = PAGES.find(item => route === `docs/${item.id}`) ?? PAGES[0];
  // The three-step page is gone: its link (the documentation's button) starts a new integration in the editor.
  useEffect(() => { if (route === 'add') window.location.replace('#/editor/new'); }, [route]);
  return (
    <Box sx={{ minHeight: '100vh', bgcolor: 'background.default' }}>
      <Header go={go} onMenu={() => setMenu(true)} />
      <Suspense fallback={<LinearProgress aria-label="loading" />}>
        {route === 'editor' || route === 'editor/new' || route === 'add' ? <Workbench startNew={route !== 'editor'} />
          : route === 'local' || route.startsWith('local/') ? <LivePage id={route.split('/')[1] || null} go={go} />
          : <DocsLayout page={page} go={go} menuOpen={menu} onMenuClose={() => setMenu(false)} />}
      </Suspense>
    </Box>
  );
}

/** The language the visitor came with from perecix.hu (?lang=en), else the browser's. */
function startLanguage(): Language {
  const asked = new URLSearchParams(window.location.search).get('lang');
  return LANGUAGES.find(item => item.code === asked)?.code ?? browserLanguage();
}

export function App() {
  const [language, setLanguage] = useState<Language>(startLanguage);
  useEffect(() => {
    document.documentElement.lang = language;
    document.title = language === 'hu' ? 'Perecix Home – Fejlesztőknek' : 'Perecix Home – Developers';
  }, [language]);
  return (
    <I18nProvider language={language} onLanguageChange={setLanguage}>
      <Site />
    </I18nProvider>
  );
}
