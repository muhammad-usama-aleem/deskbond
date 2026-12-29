#define _GNU_SOURCE
#include <dlfcn.h>
#include <stdlib.h>
#include <poll.h>
#include <unistd.h>
/* the network thread waits on 2+ sockets without a timeout; hold it up 60 ms after it wakes */
int poll(struct pollfd*,nfds_t,int);
int __poll_chk(struct pollfd*p,nfds_t n,int t,size_t l){return poll(p,n,t);}
int poll(struct pollfd*p,nfds_t n,int t){static int(*f)(struct pollfd*,nfds_t,int);if(!f)f=dlsym(RTLD_NEXT,"poll");int r=f(p,n,t);if(n>=2&&t==-1&&r>0){static int once;if(!once){once=1;write(2,"SHIM ACTIVE\n",12);}if(!access(getenv("ARM"),F_OK))usleep(60000);};return r;}
