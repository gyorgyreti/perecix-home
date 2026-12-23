/** The documentation's frame (as on the wireframe): sidebar of the sections, breadcrumb, the page, "On this page". */
import { Box, Breadcrumbs, Container, Drawer, List, ListItemButton, ListItemText, ListSubheader, Typography } from '@mui/material';
import { useLocalized } from '@george-home/shared-ui';
import { PAGES, SECTIONS, type Page } from './pages';
import { T } from './text';

export function Sidebar({ current, go }: { current: string; go: (target: string) => void }) {
  const pick = useLocalized();
  return (
    <Box component="nav" aria-label="docs" sx={{ width: 248, flexShrink: 0, py: 2 }}>
      {SECTIONS.map(section => (
        <List key={section.id} dense subheader={
          <ListSubheader disableSticky sx={{ bgcolor: 'transparent', fontSize: 11, fontWeight: 700, letterSpacing: '0.06em', lineHeight: '32px' }}>
            {pick(section.title).toUpperCase()}
          </ListSubheader>}>
          {PAGES.filter(page => page.section === section.id).map(page => (
            <ListItemButton key={page.id} selected={page.id === current} onClick={() => go(`docs/${page.id}`)} sx={{ borderRadius: 1.5, mx: 1 }}>
              <ListItemText primary={pick(page.title)} primaryTypographyProps={{ fontWeight: page.id === current ? 650 : 400, fontSize: 14 }} />
            </ListItemButton>
          ))}
        </List>
      ))}
    </Box>
  );
}

export function DocsLayout({ page, go, menuOpen, onMenuClose }: {
  page: Page; go: (target: string) => void; menuOpen: boolean; onMenuClose: () => void;
}) {
  const pick = useLocalized();
  const section = SECTIONS.find(item => item.id === page.section)!;
  const Content = page.Content;
  return (
    <Box sx={{ display: 'flex', minHeight: 'calc(100vh - 65px)' }}>
      <Box sx={{ display: { xs: 'none', md: 'block' }, borderRight: 1, borderColor: 'divider' }}>
        <Sidebar current={page.id} go={go} />
      </Box>
      <Drawer open={menuOpen} onClose={onMenuClose} sx={{ display: { md: 'none' } }}>
        <Sidebar current={page.id} go={target => { onMenuClose(); go(target); }} />
      </Drawer>
      <Container maxWidth="md" sx={{ py: { xs: 3, sm: 4 }, minWidth: 0 }}>
        <Breadcrumbs sx={{ mb: 1, fontSize: 13 }}>
          <Typography fontSize={13} color="text.secondary"><T hu="Fejlesztőknek" en="Developers" /></Typography>
          <Typography fontSize={13} color="text.secondary">{pick(section.title)}</Typography>
        </Breadcrumbs>
        <Typography variant="h4" component="h1" mb={3}>{pick(page.title)}</Typography>
        <Content go={go} />
      </Container>
      <Box component="aside" sx={{ display: { xs: 'none', lg: 'block' }, width: 220, flexShrink: 0, pt: 12, pr: 2 }}>
        <Box sx={{ position: 'sticky', top: 24, borderLeft: 1, borderColor: 'divider', pl: 2 }}>
          <Typography fontSize={13} fontWeight={650} mb={1}><T hu="Ezen az oldalon" en="On this page" /></Typography>
          {page.toc.map(item => (
            <Typography key={item.id} fontSize={13} color="text.secondary" mb={0.75} sx={{ cursor: 'pointer', '&:hover': { color: 'text.primary' } }}
              onClick={() => document.getElementById(item.id)?.scrollIntoView({ behavior: 'smooth' })}>
              {pick(item.title)}
            </Typography>
          ))}
        </Box>
      </Box>
    </Box>
  );
}
