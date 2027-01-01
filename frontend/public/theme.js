;(function () {
  var t = null
  try {
    t = localStorage.getItem('theme')
  } catch {
    /* storage blocked */
  }
  if (t !== 'light' && t !== 'dark') {
    t = window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light'
  }
  document.documentElement.dataset.theme = t
})()
